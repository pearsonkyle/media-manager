# Troubleshooting

## A phone or tablet can't connect
Open **Settings → Devices seen** on the computer. If the device isn't listed, its requests never arrived:
- Type `http://` in full. "HTTPS-only" browser modes break plain-http addresses.
- Use the same wifi, not a guest network (guest networks keep devices apart) and not mobile data.
- A VPN on the phone (VPN apps, iCloud Private Relay) can swallow local addresses: turn on its LAN option or pause it.
- iPhone with Chrome/Firefox/Brave: Settings → Apps → *browser* → **Local Network** on.
- Some routers isolate clients on one band: try the other one (2.4 vs 5 GHz).

Listed as "refused"? The device is on another network than the trusted one, so it needs the token (scan the QR code).

## Firewall / VPN on the computer
- **NordVPN** blocks the local network unless you run `nordvpn set lan-discovery on` once. Settings warns when it's off.
- **ufw**: `sudo ufw allow from 192.168.1.0/24 to any port 8765 proto tcp` (use your own subnet).

## Service
    systemctl --user status media-dashboard
    journalctl --user -u media-dashboard -f
    loginctl enable-linger "$USER"     # keep running while logged out

The service waits up to 10 minutes for the media drive and files nothing while it's missing (Drive dot turns red).

## Torrent search
- "torlink not built": run `./setup.sh`, or point `[torlink] dir` at your own checkout.
- A source shows "offline": that site is down or blocking; the others still work.
- Extra indexers (any RSS/Torznab feed) go in `~/.config/torlink/config.json`:

      { "indexers": [ { "name": "AnimeTosho", "url": "https://feed.animetosho.net/api?t=search&q={query}", "categories": ["anime"] } ] }
