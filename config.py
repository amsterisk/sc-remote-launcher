"""Plugin-global configuration: the launch command templates and probe timeout.

Stored via PluginBase.get_settings()/set_settings() so every key action shares one
set of launch mechanisms. Per-key details (name, address, protocol) live on each
action's own settings instead. Shape:

    {
      "ssh_cmd":      "gnome-terminal -- ssh {address}",
      "rdp_cmd":      "remmina -c rdp://{address}",
      "rustdesk_cmd": "rustdesk --connect {address}",
      "timeout":      1.0          # seconds for the TCP online probe
    }

Command templates support the placeholders {target} (the key's "Connect to"
value, or its Address if blank) and {name}; {address} is accepted as an alias for
{target}. Templates are split into argv with shlex, so values needn't be quoted.
"""

DEFAULTS = {
    "ssh_cmd": "gnome-terminal -- ssh {target}",
    "rdp_cmd": "remmina -c rdp://{target}",
    "rustdesk_cmd": "rustdesk --connect {target}",
    "web_cmd": "google-chrome {url}",
    "timeout": 1.0,
}


def load(plugin_base) -> dict:
    s = plugin_base.get_settings() or {}
    cfg = dict(DEFAULTS)
    for k in DEFAULTS:
        if k in s and s[k] not in (None, ""):
            cfg[k] = s[k]
    return cfg


def save(plugin_base, cfg: dict) -> None:
    s = plugin_base.get_settings() or {}
    for k in DEFAULTS:
        if k in cfg:
            s[k] = cfg[k]
    plugin_base.set_settings(s)


# Map a per-key protocol id to its command-template key and default probe port.
CMD_KEY = {"ssh": "ssh_cmd", "rdp": "rdp_cmd", "rustdesk": "rustdesk_cmd"}
DEFAULT_PORT = {"ssh": 22, "rdp": 3389, "rustdesk": 21118}
