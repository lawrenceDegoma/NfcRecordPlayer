# Optional Spotify mode (Spotify Soloist)

> **Local files are the default and the recommended gift configuration.** They work
> offline, forever, with no accounts. Spotify mode is opt-in, needs the network and a
> Premium account, and needs a **fresh Soloist build at least every 90 days**. Don't
> give a Spotify-only console as a maintenance-free gift.

Status: the client is implemented against the official WebSocket reference and tested
against a mock server. **It has not yet been run against a real Soloist build or on
the Pi.** Treat this page as the plan for Phase 3.

## What the official docs say (and what we do about it)

| Fact (developer.spotify.com/documentation/soloist) | Consequence here |
| --- | --- |
| Linux builds for `aarch64`, `armv7l`, `x86_64`; AArch64 tested on a Pi 3 A+ with Trixie. Pi Zero 2 W isn't mentioned. | Use the build matching `uname -m`. Zero 2 W support is unverified: test it before relying on it. |
| The API key comes from the Spotify for Developers dashboard and needs a **Premium** account. It's passed as `--api-key` on every start. | Key lives in `/etc/record-console/soloist.env` (0600). Never in `config.yaml`, logs or git. |
| Audio goes to **PipeWire** (falls back to PulseAudio). ALSA device selection isn't documented. | Spotify mode needs PipeWire on the Pi. Point mpv at PipeWire too (`audio_device: pipewire`) so both share the amplifier. |
| WebSocket API: `--ws ADDR:PORT`, JSON frames, **no authentication, TLS or Origin checks**. | We bind to `127.0.0.1:8765` only. `config.py` refuses any non-loopback URL, and the client checks again. Never proxy it. |
| Commands: `play` (+`uri`; no `uri` resumes), `pause`, `set_volume`, `set_shuffle`, `set_repeat_track`, `set_repeat_context`, `activate`, … Acks are `command_result` / `error` **without a request id**. | One command in flight at a time. |
| No "track finished" event and **no documented way to disable autoplay** over the WebSocket. | Before each play: shuffle off, repeat-track off, repeat-context off. Then a **controlled stop**: when the player moves to another item or goes `idle` after our track started, we pause and treat the single as finished. **Limitation:** a fraction of a second of the next track may be heard. |
| There's no `stop` command. | Stop = pause. |
| Builds expire 90 days after their build date. Exit code `10` = expired. `--version` prints the build timestamp; format undocumented. | `record-console diagnostics` parses the date best-effort and warns 21 days ahead. The unit sets `RestartPreventExitStatus=10` so an expired build doesn't restart-loop. |
| Don't redistribute the binaries. | Never committed (`.gitignore`), never auto-downloaded. You fetch it yourself. |

## Setup (after local mode passes every gate)

1. On the Pi, check the architecture with `uname -m`. Then download the matching archive
   yourself from the official downloads page, and install it:
   ```bash
   sudo install -m 755 soloist /usr/local/bin/soloist
   soloist --version
   ```
2. Install PipeWire for the service account and keep its session alive at boot:
   ```bash
   sudo apt install pipewire pipewire-pulse wireplumber
   sudo loginctl enable-linger recordconsole
   ```
3. Create the key file. Paste your key into the editor; it never appears on screen
   or in shell history:
   ```bash
   sudo install -m 600 -o recordconsole -g recordconsole .env.example /etc/record-console/soloist.env
   sudo -e /etc/record-console/soloist.env
   ```
4. Install the user unit. Follow the commands at the top of
   `deployment/soloist.service.example`.
5. Pair once: open Spotify on a phone on the same Wi-Fi network and pick
   "Record Console" in the device list. The session is stored in Soloist's data dir.
6. Enable Spotify mode, then point records at tracks:
   ```yaml
   # /etc/record-console/config.yaml
   spotify:
     enabled: true
   playback:
     local:
       audio_device: pipewire
   ```
   ```bash
   sudo /opt/record-console/venv/bin/pip install 'websockets>=12'
   record-console set-media styles-golden --spotify-uri spotify:track:<22 chars> --backend spotify
   sudo systemctl restart record-console
   ```
   Only use track URIs you copied from Spotify ("Share → Copy link", then convert to
   `spotify:track:…`). Never guess them.

## Failure behaviour

Every failure is reported on the LED and in the logs, and none of them blocks local mode:
* Soloist not running
* not paired
* network down
* region-blocked track
* expired build

A record that prefers Spotify while Spotify is disabled shows the "not set up"
triple-flash. Spotify is not offline-capable.

## Renewing the build (every ≤ 90 days)

```bash
record-console diagnostics            # shows "Soloist build expires YYYY-MM-DD (N days left)"
# download the same architecture's archive from the official page, then:
sudo install -m 755 soloist /usr/local/bin/soloist
sudo -u recordconsole XDG_RUNTIME_DIR=/run/user/$(id -u recordconsole) systemctl --user restart soloist
```
