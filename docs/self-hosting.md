# Self-hosting OwnBand privately

OwnBand is a single process (`ownband serve`) that serves the dashboard, your exported data and the optional
Coach API. It binds to `127.0.0.1` and has **no authentication**. That is deliberate: the data is yours alone,
so the right place for it is a private network, never the public internet.

## 1. On the same machine

```bash
make analyze && make serve      # http://127.0.0.1:8799
```

## 2. On a small always-on server (recommended)

Sync and analysis need Bluetooth, so they usually run on the computer near the band; the server only needs
the three JSON files.

```bash
# .env on your laptop
OWNBAND_DEPLOY_HOST=my-server        # an SSH host alias from ~/.ssh/config
OWNBAND_DEPLOY_DIR=ownband

make deploy                        # app + data, installs a systemd *user* service `ownband.service`
deploy/deploy.sh --data            # later: push fresh data only (seconds)
```

The service runs `ownband serve` on `127.0.0.1:8799`. Put the Coach key, if any, in
`~/.config/ownband/env` on the server (`chmod 600`), never in the repository.

## 3. Reach it from your phone — privately

With [Tailscale](https://tailscale.com) on the server and the phone:

```bash
tailscale serve --bg --https=443 http://127.0.0.1:8799
```

This gives you `https://<machine>.<tailnet>.ts.net/` with a valid certificate, reachable only by devices in
your tailnet. Do **not** use `tailscale funnel`, which publishes to the internet.

`tailscale serve` (like most reverse proxies) forwards the original `Host` header. OwnBand rejects unknown host
names to protect against DNS rebinding, so add yours on the server:

```bash
echo 'OWNBAND_ALLOWED_HOSTS=<machine>.<tailnet>.ts.net' >> ~/.config/ownband/env
systemctl --user restart ownband
```

Want a custom domain inside the tailnet? Point a DNS record at the machine's tailnet IP (it is unreachable
from the internet anyway) and terminate TLS with a reverse proxy that obtains certificates through a DNS-01
challenge, listening only on the tailnet interface. Keep DNS API tokens outside the repository with the
narrowest scope your DNS provider allows.

## 4. Daily sync

A systemd user timer on the laptop works well:

```ini
# ~/.config/systemd/user/ownband-sync.service
[Service]
Type=oneshot
WorkingDirectory=%h/ownband
ExecStart=/bin/sh -c 'uv run ownband sync && uv run ownband analyze && deploy/deploy.sh --data'

# ~/.config/systemd/user/ownband-sync.timer
[Timer]
OnCalendar=*-*-* 07..11:00,30
Persistent=true
[Install]
WantedBy=timers.target
```

## 5. Install on the phone

Open the URL in Safari (iOS) or Chrome (Android) and choose **Add to Home Screen**. The app works offline
with the last data it saw.
