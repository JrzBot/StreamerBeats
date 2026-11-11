# StreamerBeats for Firebot

This single Firebot custom script replaces the separate StreamerBeats command scripts.

## Install

1. Open Firebot.
2. Go to **Settings > Plugins & Scripts**.
3. Confirm Plugins & Scripts are enabled.
4. Click **Install From File**.
5. Select `streamerbeats-firebot.js`.
6. Restart or reload Firebot if prompted.

## Commands

Create each Firebot custom command in Advanced Mode. Add a **Run Custom Script** effect, select `streamerbeats-firebot.js`, and choose the matching action.

| Command | Action |
| --- | --- |
| `!song` | `song` |
| `!nextsong` | `nextsong` |
| `!upnext` | `upnext` |
| `!sr` | `request` |
| `!wrongsong` | `wrongsong` |
| `!srpause` | `pause` |
| `!srplay` | `play` |
| `!sron` | `requests-on` |
| `!sroff` | `requests-off` |
| `!vol` | `volume` |
| Skip command | `skip` |
| `!songlike` | `songlike` |

Leave the StreamerBeats address at `http://127.0.0.1:8765` when Firebot and StreamerBeats run on the same computer.

## Test

Start StreamerBeats first, then Firebot. Test `!song`, followed by `!sr <song>` and `!wrongsong`.
