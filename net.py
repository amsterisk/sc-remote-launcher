"""Network probe + connection launcher.

Online probe: a TCP connect from *inside* the flatpak sandbox (StreamController
ships with network access). The catch — the sandbox runtime can't resolve mDNS
`.local` names (getaddrinfo returns EAI_AGAIN), which is exactly what LAN hosts
use. So names are resolved on the *host* via `getent` (which sees Avahi/mDNS) and
the sandbox then connects to the resulting IP. IP literals and ordinary DNS names
that the sandbox can resolve skip the host hop.

Launching the connection runs a *host* GUI app (gnome-terminal, remmina,
rustdesk) the sandbox can't see, so it goes through `flatpak-spawn --host` — with
cwd=$HOME, since the sandbox cwd /app/bin/StreamController doesn't exist there.
"""

import ipaddress
import os
import shlex
import socket
import subprocess
import threading

from loguru import logger as log


def _in_flatpak() -> bool:
    return os.path.isfile("/.flatpak-info")


def _host_cwd() -> str:
    return os.path.expanduser("~")


def parse_host_port(address: str, default_port: int) -> tuple[str, int]:
    """Pull a host[:port] out of an address, ignoring any 'user@'.

    Accepts 'host', 'user@host', 'host:2222', 'user@host:2222'. A port in the
    address wins over default_port. Returns ('', default_port) for blank input.
    """
    a = (address or "").strip()
    if "@" in a:
        a = a.rsplit("@", 1)[1]
    port = default_port
    # Only a trailing ':<digits>' is a port (count==1 avoids tripping on IPv6).
    if ":" in a and a.count(":") == 1 and a.rsplit(":", 1)[1].isdigit():
        a, p = a.rsplit(":", 1)
        port = int(p)
    return a, port


def _is_ip(s: str) -> bool:
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False


# host name -> resolved IP. Dropped on a failed connect so a changed lease or a
# transiently-down host gets re-resolved rather than pinned to a stale address.
_RESOLVE_CACHE: dict[str, str] = {}
_RESOLVE_LOCK = threading.Lock()


# mDNS resolution of an *absent* .local host blocks until Avahi gives up, so cap
# the getent call. A timeout/miss just means "not resolvable right now" -> the
# caller reports the host offline; that's expected for an off machine, so it is
# not logged as an error (it would spam the log every poll for each offline key).
_RESOLVE_TIMEOUT = 2.0


def _host_getent(host: str) -> str | None:
    """Resolve a name on the host (sees mDNS .local); returns an IP or None."""
    cmd = ["getent", "hosts", host]
    if _in_flatpak():
        cmd = ["flatpak-spawn", "--host", *cmd]
    try:
        r = subprocess.run(cmd, cwd=_host_cwd(), capture_output=True, text=True,
                           timeout=_RESOLVE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None  # host almost certainly offline; expected, stay quiet
    except Exception as e:
        log.debug(f"RemoteLauncher: getent {host}: {type(e).__name__}: {e}")
        return None
    if r.returncode != 0:
        return None
    parts = r.stdout.split()
    return parts[0] if parts and _is_ip(parts[0]) else None


def resolve(host: str) -> str | None:
    """Resolve host to an IP, trying the sandbox first then the host (for mDNS)."""
    if not host:
        return None
    if _is_ip(host):
        return host
    with _RESOLVE_LOCK:
        if host in _RESOLVE_CACHE:
            return _RESOLVE_CACHE[host]
    ip = None
    try:
        ip = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)[0][4][0]
    except OSError:
        ip = _host_getent(host)  # sandbox can't do mDNS; the host can
    if ip:
        with _RESOLVE_LOCK:
            _RESOLVE_CACHE[host] = ip
    return ip


def is_online(host: str, port: int, timeout: float = 1.0) -> bool:
    """True if a TCP connection to host:port succeeds within timeout."""
    ip = resolve(host)
    if not ip:
        return False
    try:
        with socket.create_connection((ip, int(port)), timeout=timeout):
            return True
    except OSError:
        with _RESOLVE_LOCK:
            _RESOLVE_CACHE.pop(host, None)  # maybe stale; re-resolve next probe
        return False


def build_argv(template: str, target: str, name: str) -> list[str]:
    """Split a command template into argv, then fill placeholders per token.

    {target} is the connection target; {address} is accepted as an alias for it.
    """
    argv = []
    for tok in shlex.split(template or ""):
        argv.append(tok.replace("{target}", target)
                       .replace("{address}", target)
                       .replace("{name}", name))
    return argv


def _spawn(argv: list[str]) -> bool:
    """Spawn a detached host GUI command. Returns False if it can't start."""
    if not argv:
        log.error("RemoteLauncher: empty launch command template")
        return False
    cmd = ["flatpak-spawn", "--host", *argv] if _in_flatpak() else argv
    try:
        # start_new_session so the GUI app outlives StreamController.
        subprocess.Popen(cmd, cwd=_host_cwd(), start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        log.error(f"RemoteLauncher: failed to launch {cmd}: {type(e).__name__}: {e}")
        return False


def launch(template: str, target: str, name: str) -> bool:
    """Open the configured SSH/RDP/RustDesk session, detached."""
    return _spawn(build_argv(template, target, name))


def launch_web(template: str, url: str) -> bool:
    """Open a URL in the configured browser, detached. Template uses {url}."""
    argv = [tok.replace("{url}", url) for tok in shlex.split(template or "")]
    return _spawn(argv)
