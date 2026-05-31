# Remote Launcher

A [StreamController](https://github.com/StreamController/StreamController) plugin that shows whether a
remote machine is online and opens a session to it from a Stream Deck key — over **SSH**, **RDP**,
**RustDesk**, or a **web UI** in your browser.

Each key shows the machine's name, a protocol glyph, and a live online/offline dot. A press opens the
connection; when the machine is offline the press does nothing.

## Action

**Remote Connect** (key action). The key face draws:

- a **protocol glyph** (top-left): terminal (SSH), monitor (RDP), or dual-screen (RustDesk);
- a **web glyph** (a globe, drawn first) when a web port is configured;
- an **online/offline dot** (top-right): green = online, red = offline, grey = unknown/not probed;
- the machine **name** below centre. The whole face dims when the machine is offline.

### Press behaviour

- **No web port:** a single press opens the SSH/RDP/RustDesk session.
- **Web port set:** a **single press** opens `http://<address>:<web port>` in the browser; a **double
  press** opens the SSH/RDP/RustDesk session.
- **Offline:** a press does nothing. *Unknown* status (polling off, not yet probed, or a RustDesk-by-ID
  key with no reachable host) is allowed through, since the plugin can't prove the machine is down.

## How online status is checked

The key opens a **TCP connection** to the machine and treats success as "online" — so it reflects whether
the service you'll actually use is reachable (not just whether the box answers ping, which Windows/RDP
hosts block by default).

Because StreamController runs in a Flatpak sandbox that **cannot resolve mDNS `.local` names**, names are
resolved on the host (via `getent`, which sees Avahi) and the sandbox then connects to the resulting IP.
IP addresses and ordinary DNS names work directly. An unresolvable/unreachable host simply reads offline.

## Configuration

### Per key (the key's action settings)

| Field | Meaning |
|---|---|
| **Name** | Label shown on the key, e.g. `Wiles`. |
| **Address (probed for status)** | Host checked for online status, e.g. `wiles.local`, `10.0.0.9`, or `host:2222`. |
| **Connect to** | What the launch command connects to — an SSH-config alias (`wiles`), `user@host`, or a RustDesk ID. Blank = use the Address. |
| **Protocol** | SSH, RDP, or RustDesk (used by a single press without a web port, or a double press with one). |
| **Web port** | `0` = none. When set, a single press opens `http://<address>:<port>` and a double press opens the protocol session. |
| **Status port** | `0` = the protocol's default (SSH 22 / RDP 3389 / RustDesk 21118). Set this to probe a different port (e.g. a web port). |
| **Poll interval (s)** | How often to re-check status. `0` = don't probe (status stays neutral and a press is always allowed). |

A key needs only **Address** filled in for the simplest case — *Connect to* falls back to it.

### Plugin-wide (Settings → Plugins → Remote Launcher → Open Settings)

The launch commands are shared by all keys and run on the **host** via `flatpak-spawn --host`. Defaults:

- **SSH** — `gnome-terminal -- ssh {target}`
- **RDP** — `remmina -c rdp://{target}`
- **RustDesk** — `rustdesk --connect {target}`
- **Web** — `google-chrome {url}`

Placeholders: `{target}` (the key's *Connect to*, or its *Address* if blank), `{name}`, and `{url}` (web
only). `{address}` is accepted as an alias for `{target}`. Commands are split with shell rules, so values
needn't be quoted. **Probe timeout (s)** controls how long the online check waits.

## Requirements

- Whichever clients you launch must be installed on the **host**: an SSH client + terminal
  (`gnome-terminal`), an RDP client (`remmina` or `freerdp`), `rustdesk`, and/or `google-chrome`. Edit the
  command templates to match what you have.
- StreamController reaches these via `flatpak-spawn --host`, which the Flatpak already permits.

## Install (development)

Symlink the plugin into StreamController's Flatpak plugin directory, then restart the app:

```sh
ln -sfn "$PWD" ~/.var/app/com.core447.StreamController/data/plugins/com_amsterisk_RemoteLauncher
flatpak kill com.core447.StreamController; flatpak run com.core447.StreamController
```

## Notes

- **RustDesk** usually connects by ID through a relay, so there may be no port to probe — leave **Address**
  blank (status stays neutral, press allowed) or set it to the machine's reachable LAN host for a real
  indicator. Put the RustDesk ID in **Connect to**.
- The online dot tracks the **Status port**. If a machine's web UI matters more than its shell, set
  **Status port** to the web port so the indicator follows that service.
- Multiple keys probe independently; checks are cheap TCP connects.

## License

MIT — see [LICENSE](LICENSE).
