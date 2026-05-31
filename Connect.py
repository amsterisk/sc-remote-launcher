import glob
import os
import threading

from loguru import logger as log

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from PIL import Image, ImageDraw, ImageFont

from src.backend.PluginManager.ActionBase import ActionBase

from . import config, net

DEFAULT_POLL = 10  # seconds between online probes

PROTOCOLS = [("ssh", "SSH"), ("rdp", "RDP"), ("rustdesk", "RustDesk")]
PROTO_IDS = [p[0] for p in PROTOCOLS]
PROTO_LABELS = [p[1] for p in PROTOCOLS]

# Status the key face can show.
ONLINE, OFFLINE, UNKNOWN = "online", "offline", "unknown"

_COL_FG = (255, 255, 255, 255)
_COL_DIM = (150, 150, 150, 255)
_COL_ON = (61, 220, 132, 255)    # green
_COL_OFF = (200, 70, 70, 255)    # red
_COL_UNK = (120, 120, 120, 255)  # grey

_ICON_CY = 0.16        # vertical centre for the corner glyphs (fraction of size)
_ICON_MARGIN = 0.10    # horizontal inset from the edges (fraction of size)
_LABEL_MAX = 0.26      # max name font size (fraction of size); longer text shrinks


_FONT_PATH = None


def _font_path() -> str | None:
    global _FONT_PATH
    if _FONT_PATH is None:
        prefs = ["/usr/share/fonts/google-crosextra-carlito/Carlito-Bold.ttf",
                 "/usr/share/fonts/cantarell/Cantarell-Bold.ttf"]
        for p in prefs:
            if os.path.exists(p):
                _FONT_PATH = p
                break
        else:
            for pat in ("/usr/share/fonts/**/*Bold.ttf", "/usr/share/fonts/**/*.ttf"):
                found = sorted(glob.glob(pat, recursive=True))
                if found:
                    _FONT_PATH = found[0]
                    break
    return _FONT_PATH


def _font(px: int):
    try:
        p = _font_path()
        return ImageFont.truetype(p, px) if p else ImageFont.load_default()
    except Exception:
        return ImageFont.load_default()


def _draw_terminal(d, size, col, x0, cy):
    """SSH: a terminal window with a '>' prompt."""
    w = max(2, int(size * 0.022))
    sw, sh = size * 0.20, size * 0.155
    y0 = cy - sh / 2.0
    x1, y1 = x0 + sw, y0 + sh
    try:
        d.rounded_rectangle([x0, y0, x1, y1], radius=size * 0.02, outline=col, width=w)
    except Exception:
        d.rectangle([x0, y0, x1, y1], outline=col, width=w)
    # ">" chevron + underscore prompt
    px, py = x0 + sw * 0.22, y0 + sh * 0.40
    ch = sh * 0.22
    d.line([(px, py - ch), (px + sw * 0.18, py), (px, py + ch)], fill=col, width=w, joint="curve")
    d.line([(x0 + sw * 0.48, y0 + sh * 0.66), (x0 + sw * 0.80, y0 + sh * 0.66)], fill=col, width=w)


def _draw_monitor(d, size, col, x0, cy):
    """RDP: a desktop monitor glyph."""
    w = max(2, int(size * 0.022))
    sw, sh, st = size * 0.20, size * 0.135, size * 0.045
    y0 = cy - (sh + st) / 2.0
    x1, y1 = x0 + sw, y0 + sh
    try:
        d.rounded_rectangle([x0, y0, x1, y1], radius=size * 0.02, outline=col, width=w)
    except Exception:
        d.rectangle([x0, y0, x1, y1], outline=col, width=w)
    cxm = (x0 + x1) / 2
    d.line([(cxm, y1), (cxm, y1 + st)], fill=col, width=w)
    d.line([(cxm - sw * 0.28, y1 + st), (cxm + sw * 0.28, y1 + st)], fill=col, width=w)


def _draw_remote(d, size, col, x0, cy):
    """RustDesk: two overlapping screens (screen-sharing)."""
    w = max(2, int(size * 0.022))
    sw, sh = size * 0.155, size * 0.115
    y0 = cy - sh / 2.0 - size * 0.018
    off = size * 0.045
    for (ox, oy) in ((off, off), (0, 0)):  # back screen first, then front
        try:
            d.rounded_rectangle([x0 + ox, y0 + oy, x0 + ox + sw, y0 + oy + sh],
                                radius=size * 0.015, outline=col, width=w,
                                fill=(0, 0, 0, 255))
        except Exception:
            d.rectangle([x0 + ox, y0 + oy, x0 + ox + sw, y0 + oy + sh], outline=col, width=w)


def _draw_globe(d, size, col, x0, cy):
    """Web: a globe (circle + equator + meridian)."""
    w = max(2, int(size * 0.022))
    r = size * 0.092
    cx = x0 + r
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)
    d.line([(cx - r, cy), (cx + r, cy)], fill=col, width=w)              # equator
    d.ellipse([cx - r * 0.45, cy - r, cx + r * 0.45, cy + r], outline=col, width=w)  # meridian


_PROTO_GLYPH = {"ssh": _draw_terminal, "rdp": _draw_monitor, "rustdesk": _draw_remote}
_ICON_STEP = 0.255  # horizontal spacing between adjacent top-line glyphs (fraction of size)


def _draw_status(d, size, cy, status):
    """A filled status dot in the top-right corner."""
    col = {ONLINE: _COL_ON, OFFLINE: _COL_OFF}.get(status, _COL_UNK)
    r = size * 0.072
    cx = size - size * _ICON_MARGIN - r
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)


def _key_image(name: str, status: str, protocol: str, has_web: bool = False,
               size: int = 144) -> Image.Image:
    """Full key face: top-line glyphs (web first if set, then protocol) on the left,
    status dot top-right, name below centre."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cy = size * _ICON_CY
    # Name (and, by association, the whole key) dims when the machine is offline.
    fg = _COL_FG if status != OFFLINE else _COL_DIM
    # Lay the left-hand glyphs out in a row: web (first), then the protocol glyph.
    x0 = size * _ICON_MARGIN
    if has_web:
        _draw_globe(d, size, fg, x0, cy)
        x0 += size * _ICON_STEP
    _PROTO_GLYPH.get(protocol, _draw_monitor)(d, size, fg, x0, cy)
    _draw_status(d, size, cy, status)
    if name:
        max_w = size - 2 * (size * 0.08)
        fs = int(size * _LABEL_MAX)
        while fs > 10:
            try:
                tb = d.textbbox((0, 0), name, font=_font(fs))
                tw = tb[2] - tb[0]
            except Exception:
                tw = fs * len(name) * 0.6
            if tw <= max_w:
                break
            fs -= 2
        d.text((size / 2, size * 0.60), name, font=_font(fs), fill=fg, anchor="mm",
               stroke_width=max(1, int(size * 0.014)), stroke_fill=(0, 0, 0, 255))
    return img


class Connect(ActionBase):
    """Show a remote machine's online status and open a session to it on press."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_configuration = True
        self._status = UNKNOWN
        self._poll_ticks = 0
        self._polling = False
        self._busy = False  # short lock-out after a launch to swallow double presses
        self._pending_single = None  # GLib source id while waiting out the double-click window

    # ---------- per-key settings ----------
    def _name(self) -> str:
        return (self.get_settings().get("name", "") or "").strip()

    def _address(self) -> str:
        """Host probed for online status (e.g. wiles.local)."""
        return (self.get_settings().get("address", "") or "").strip()

    def _target(self) -> str:
        """What the launch command connects to (SSH alias / host / RustDesk ID).

        Falls back to the status address when not set, so a simple key only needs
        one field filled in.
        """
        return (self.get_settings().get("target", "") or "").strip() or self._address()

    def _protocol(self) -> str:
        p = self.get_settings().get("protocol", "ssh")
        return p if p in PROTO_IDS else "ssh"

    def _poll_secs(self) -> int:
        return int(self.get_settings().get("poll", DEFAULT_POLL) or 0)

    def _web_port(self) -> int:
        return int(self.get_settings().get("web_port", 0) or 0)

    def _web_enabled(self) -> bool:
        return self._web_port() > 0 and bool(self._address())

    def _status_target(self):
        """(host, port) to probe, or None when there's nothing to probe.

        Always the status address. Leaving it blank (e.g. a RustDesk-by-ID key
        with no reachable host) yields None -> status stays Unknown and the press
        is allowed through.
        """
        s = self.get_settings()
        if not self._address():
            return None
        host, port = net.parse_host_port(self._address(), config.DEFAULT_PORT[self._protocol()])
        port = int(s.get("status_port", 0) or 0) or port
        return host, port

    # ---------- lifecycle ----------
    def on_ready(self):
        self._render()
        if self._poll_secs() > 0:
            threading.Thread(target=self._probe_once, name="RLProbe", daemon=True).start()

    def on_tick(self):
        poll = self._poll_secs()
        if poll <= 0 or self._polling or not self.get_is_present():
            return
        self._poll_ticks += 1
        if self._poll_ticks < poll:
            return
        self._poll_ticks = 0
        self._polling = True
        threading.Thread(target=self._probe_once, name="RLProbe", daemon=True).start()

    def _probe_once(self):
        try:
            target = self._status_target()
            if target is None:
                new = UNKNOWN  # can't probe (e.g. RustDesk by ID) -> neutral
            else:
                cfg = config.load(self.plugin_base)
                online = net.is_online(target[0], target[1], timeout=float(cfg["timeout"]))
                new = ONLINE if online else OFFLINE
            if new != self._status:
                self._status = new
                self._render()
        finally:
            self._polling = False

    # ---------- press ----------
    DOUBLE_MS = 320  # double-click window (ms) when a web port splits single/double

    def on_key_down(self):
        # With no web port there's nothing to disambiguate: a single press opens
        # the session immediately. With a web port, a single press opens the web
        # UI and a double press opens the session, so we wait out the window.
        if not self._web_enabled():
            self._press(self._launch_session)
            return
        if self._pending_single is not None:
            # second press inside the window -> double click -> session
            GLib.source_remove(self._pending_single)
            self._pending_single = None
            self._press(self._launch_session)
        else:
            self._pending_single = GLib.timeout_add(self.DOUBLE_MS, self._fire_single)

    def _fire_single(self):
        self._pending_single = None
        self._press(self._launch_web)  # single press -> web
        return False

    def _press(self, launcher):
        """Gate a launch on status + the post-launch lock-out, then run it."""
        # Offline => do nothing. Unknown (polling off / not yet probed / RustDesk
        # by ID) is allowed through since we can't prove it's down.
        if self._status == OFFLINE or self._busy:
            return
        self._busy = True
        threading.Thread(target=launcher, name="RLLaunch", daemon=True).start()
        GLib.timeout_add(1200, self._clear_busy)

    def _clear_busy(self):
        self._busy = False
        return False

    def _launch_session(self):
        target = self._target()
        if not target:
            log.warning("RemoteLauncher: no address/target configured for this key")
            return
        cfg = config.load(self.plugin_base)
        template = cfg[config.CMD_KEY[self._protocol()]]
        if net.launch(template, target, self._name()):
            log.info(f"RemoteLauncher: launched {self._protocol()} -> {target!r}")

    def _launch_web(self):
        host, _ = net.parse_host_port(self._address(), 0)  # web uses the resolvable address
        if not host:
            log.warning("RemoteLauncher: no address for web launch")
            return
        url = f"http://{host}:{self._web_port()}"
        cfg = config.load(self.plugin_base)
        if net.launch_web(cfg["web_cmd"], url):
            log.info(f"RemoteLauncher: launched web -> {url!r}")

    # ---------- rendering ----------
    def _render(self):
        GLib.idle_add(self._render_now)

    def _render_now(self):
        try:
            self.set_center_label("", update=False)
        except Exception:
            pass
        try:
            self.set_media(image=_key_image(self._name(), self._status, self._protocol(),
                                            has_web=self._web_enabled()),
                           update=True)
        except Exception as e:
            log.error(f"RemoteLauncher: render failed: {e}")
        return False

    # ---------- per-key config UI ----------
    def get_config_rows(self):
        s = self.get_settings()

        self.name_row = Adw.EntryRow(title="Name")
        self.name_row.set_text(s.get("name", ""))
        self.name_row.connect("notify::text", self._on_text, "name")

        self.addr_row = Adw.EntryRow(title="Address (probed for status)")
        self.addr_row.set_text(s.get("address", ""))
        self.addr_row.connect("notify::text", self._on_text, "address")

        self.target_row = Adw.EntryRow(title="Connect to (SSH alias / host / RustDesk ID)")
        self.target_row.set_text(s.get("target", ""))
        self.target_row.connect("notify::text", self._on_text, "target")

        proto_model = Gtk.StringList()
        for lbl in PROTO_LABELS:
            proto_model.append(lbl)
        self.proto_row = Adw.ComboRow(title="Protocol", model=proto_model)
        cur = self._protocol()
        self.proto_row.set_selected(PROTO_IDS.index(cur) if cur in PROTO_IDS else 0)
        self.proto_row.connect("notify::selected", self._on_protocol)

        self.web_port_row = Adw.SpinRow.new_with_range(0, 65535, 1)
        self.web_port_row.set_title("Web port (0 = none)")
        self.web_port_row.set_subtitle("Single press opens http://address:port; double press opens the session")
        self.web_port_row.set_value(int(s.get("web_port", 0) or 0))
        self.web_port_row.connect("notify::value", self._on_spin, "web_port")

        self.status_port_row = Adw.SpinRow.new_with_range(0, 65535, 1)
        self.status_port_row.set_title("Status port (0 = protocol default)")
        self.status_port_row.set_value(int(s.get("status_port", 0) or 0))
        self.status_port_row.connect("notify::value", self._on_spin, "status_port")

        self.poll_row = Adw.SpinRow.new_with_range(0, 300, 1)
        self.poll_row.set_title("Poll interval (s)")
        self.poll_row.set_subtitle("How often to check online status (0 = off; press always allowed)")
        self.poll_row.set_value(int(s.get("poll", DEFAULT_POLL) or 0))
        self.poll_row.connect("notify::value", self._on_spin, "poll")

        return [self.name_row, self.addr_row, self.target_row, self.proto_row,
                self.web_port_row, self.status_port_row, self.poll_row]

    def _on_text(self, entry, _pspec, key):
        s = self.get_settings()
        s[key] = entry.get_text()
        self.set_settings(s)
        self._status = UNKNOWN  # target may have changed; re-probe next tick
        self._poll_ticks = 0
        self._render()

    def _on_protocol(self, combo, _pspec):
        s = self.get_settings()
        s["protocol"] = PROTO_IDS[combo.get_selected()]
        self.set_settings(s)
        self._status = UNKNOWN
        self._poll_ticks = 0
        self._render()

    def _on_spin(self, row, _pspec, key):
        s = self.get_settings()
        s[key] = int(row.get_value())
        self.set_settings(s)
        if key == "status_port":
            self._poll_ticks = 0
        elif key == "web_port":
            self._render()  # the web glyph appears/disappears with the port
