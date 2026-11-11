# StreamerBeats

**StreamerBeats** is an open-source Linux desktop app for stream music requests, playback control, OBS now-playing overlays, local music, and Firebot integration.

The project grew out of a private stream tool and is now being prepared as the same build its maintainer actually runs: configurable, installable, and free of user-specific credentials.

## Highlights

- Cider / Apple Music playback integration
- Twitch-oriented song request workflow through Firebot
- Request controls, queue management, `!wrongsong`, pause/play, volume, skip, and now-playing commands
- OBS browser-source overlays with one permanent StreamerBeats URL
- Live overlay previews inside StreamerBeats
- Importable `.sboverlay` packages, with legacy `.jrzoverlay` import compatibility
- Local music playback with metadata/artwork support
- Songlike playlist support
- Cider API token stored through the system Secret Service rather than in the repository
- KDE/Linux application launcher and one-command installer

## Requirements

StreamerBeats currently targets Linux and expects the following to be available:

- Python 3
- PySide6 with Qt WebEngine
- Mutagen
- `secret-tool` / a compatible Secret Service
- Cider for Apple Music playback
- OBS Studio for browser-source overlays
- Firebot if you want Twitch chat commands

Cider, Firebot, and OBS are external applications and are not bundled with StreamerBeats.

## Install

Download or clone the repository, then run:

```bash
chmod +x install.sh uninstall.sh
./install.sh
```

The installer places the application in:

```text
~/.local/share/streamerbeats/
```

and creates a Linux desktop launcher plus the StreamerBeats application icon.

Launch **StreamerBeats** from your application menu after installation.

### Updating

Running `install.sh` again updates the application files while leaving the existing StreamerBeats runtime directory in place. Keep a backup of important personal configuration before major upgrades.

### Uninstalling

```bash
./uninstall.sh
```

The provided uninstaller removes the application/launcher files while preserving the StreamerBeats user-data directory by default.

## First-run setup

### 1. Cider connection

Open **Settings → Cider Connection**.

Paste the Cider API token into the masked token field, choose **Save Token**, then use **Test Cider Connection**.

StreamerBeats stores the token in the system Secret Service under:

```text
application=streamerbeats
credential=cider-api
```

The token value is **not** stored in the repository or in `streamerbeats.py`.

### 2. Songlike playlist

Under **Settings → Songlike Playlist**, configure:

- Playlist Name
- Playlist ID / Key

Use **Test Playlist** before saving.

A fresh public installation does not contain the maintainer's playlist name or playlist ID.

### 3. Firebot

StreamerBeats exposes a local Firebot-facing API on the same computer. The included integration lives in:

```text
integrations/firebot/
```

See [integrations/firebot/README.md](integrations/firebot/README.md) for Firebot setup.

For normal same-PC use, the local addresses use `127.0.0.1` / `localhost`, which means **this computer**.

### 4. OBS

StreamerBeats displays its permanent OBS browser-source URL in the application. The default local URL is:

```text
http://127.0.0.1:8765/overlay
```

Add that URL as an OBS Browser Source. Changing the active overlay inside StreamerBeats changes what the permanent browser source displays, so you do not need a separate OBS source for every theme.

The application currently recommends a base Browser Source size of:

```text
520 × 150
```

Individual imported overlays may declare their own recommended dimensions.

## Overlay gallery

StreamerBeats includes an overlay gallery with embedded live previews.

Installed overlay packages are discovered automatically and can display live artwork, track metadata, progress, and animation in the gallery.

### Overlay packages

The current package extension is:

```text
.sboverlay
```

Legacy `.jrzoverlay` packages can still be imported for compatibility.

The bundled overlay designs are project-created themes. The Wave design is an original StreamerBeats implementation of a waveform-style playback visualization.

## Local music

The **Local Music** tab lets you select a music folder, rescan it, play local tracks, and return playback to Cider.

The **Clear** control removes the selected folder from StreamerBeats and clears the local library listing. It does not delete the user's music files.

## Firebot commands

The included Firebot integration supports StreamerBeats actions used by commands such as:

| Example command | Purpose |
| --- | --- |
| `!song` | Show current track |
| `!nextsong` | Show the next track |
| `!upnext` | Show upcoming tracks |
| `!sr <song>` | Request a song |
| `!wrongsong` | Remove the viewer's latest queued request from StreamerBeats and Cider Up Next |
| `!srpause` | Pause music |
| `!srplay` | Resume music |
| `!sron` | Open song requests |
| `!sroff` | Close song requests |
| `!vol <value>` | Set chat-controlled music volume |
| `!songlike` | Add the current track to the configured Songlike playlist |

Exact Firebot command setup is documented in [integrations/firebot/README.md](integrations/firebot/README.md).

## Privacy and credentials

StreamerBeats is designed so personal runtime information does not need to live in the repository.

Do not commit:

- `ui-settings.json`
- `requests.db`
- `overlay-theme.txt`
- logs
- raw audio/capture files
- `.env` files
- private keys
- backups
- local music

The included `.gitignore` excludes the common runtime/private files used by StreamerBeats.

See [docs/SECURITY.md](docs/SECURITY.md) for additional notes.

## Project layout

```text
StreamerBeats/
├── app/
│   └── streamerbeats.py
├── assets/
│   └── streamerbeats.png
├── overlays/
├── integrations/
│   └── firebot/
├── docs/
│   └── SECURITY.md
├── install.sh
├── uninstall.sh
├── LICENSE
├── THIRD_PARTY_NOTICES.md
└── README.md
```

## License

StreamerBeats is released under the **GNU General Public License v3.0 only** (`GPL-3.0-only`).

See [LICENSE](LICENSE) for the license text and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for dependency and external-software notices.

## Assets

The StreamerBeats application icon was generated with Microsoft Copilot for this project.

Apple Music, Cider, Firebot, OBS, Twitch, Qt/PySide6, Python, and other third-party names and trademarks belong to their respective owners. Their mention here describes compatibility or interoperability and does not imply endorsement.

---

Built for streamers who want the music-request system they run themselves to be the same one they share with everyone else.
