"""Plugin-global settings UI: the launch command templates and probe timeout.

Returned from PluginBase.get_settings_area() as a single Adw.PreferencesGroup.
The fields are static (no add/remove), so the group is built once and each field
saves in place. Actions read the templates fresh on every press.
"""

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw

from . import config

PLACEHOLDER_HELP = "Use {target} (the key's Connect-to / Address) and {name}. Run on the host."


class PluginSettings:
    def __init__(self, plugin_base):
        self.plugin_base = plugin_base

    def get_settings_area(self) -> Adw.PreferencesGroup:
        cfg = config.load(self.plugin_base)
        group = Adw.PreferencesGroup(title="Launch commands")

        help_row = Adw.ActionRow(title="Placeholders")
        help_row.set_subtitle(PLACEHOLDER_HELP)
        help_row.set_activatable(False)
        group.add(help_row)

        group.add(self._cmd_row("SSH command", "ssh_cmd", cfg))
        group.add(self._cmd_row("RDP command", "rdp_cmd", cfg))
        group.add(self._cmd_row("RustDesk command", "rustdesk_cmd", cfg))
        group.add(self._cmd_row("Web command ({url})", "web_cmd", cfg))

        timeout = Adw.SpinRow.new_with_range(0.2, 10.0, 0.1)
        timeout.set_digits(1)
        timeout.set_title("Probe timeout (s)")
        timeout.set_subtitle("How long the TCP online check waits before giving up")
        timeout.set_value(float(cfg.get("timeout", 1.0)))
        timeout.connect("notify::value", self._on_timeout)
        group.add(timeout)

        return group

    def _cmd_row(self, title: str, key: str, cfg: dict) -> Adw.EntryRow:
        row = Adw.EntryRow(title=title)
        row.set_text(cfg.get(key, ""))
        row.connect("notify::text", self._on_cmd, key)
        return row

    def _on_cmd(self, entry, _pspec, key):
        cfg = config.load(self.plugin_base)
        cfg[key] = entry.get_text()
        config.save(self.plugin_base, cfg)

    def _on_timeout(self, row, _pspec):
        cfg = config.load(self.plugin_base)
        cfg["timeout"] = round(float(row.get_value()), 1)
        config.save(self.plugin_base, cfg)
