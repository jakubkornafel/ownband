#!/usr/bin/env bash
# Copy OwnBand (app + exported data) to your own Linux server over SSH and run it as a systemd user service.
#
#   deploy/deploy.sh          app + data + restart
#   deploy/deploy.sh --data   data only (fast; e.g. after every `ownband analyze`)
#
# Configuration (environment or .env): OWNBAND_DEPLOY_HOST (required, an SSH host),
# OWNBAND_DEPLOY_DIR (default "ownband", relative to the remote home), OWNBAND_EXPORT_DIR (local, default data/export).
# The service listens on 127.0.0.1 only. Expose it privately, e.g. `tailscale serve` (docs/self-hosting.md).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && set -a && . ./.env && set +a
[ -f "${XDG_CONFIG_HOME:-$HOME/.config}/ownband/env" ] && set -a && . "${XDG_CONFIG_HOME:-$HOME/.config}/ownband/env" && set +a
HOST="${OWNBAND_DEPLOY_HOST:?set OWNBAND_DEPLOY_HOST (an SSH host alias)}"
DIR="${OWNBAND_DEPLOY_DIR:-ownband}"
EXPORT="${OWNBAND_EXPORT_DIR:-data/export}"

push_data() {
  ssh "$HOST" "mkdir -p ~/$DIR/data/export"
  if compgen -G "$EXPORT/*.json" >/dev/null; then
    rsync -az "$EXPORT"/*.json "$HOST:$DIR/data/export/"
  else
    echo "no $EXPORT/*.json yet; the dashboard will show sample data"
  fi
}

push_app() {
  local rhome
  rhome="$(ssh "$HOST" 'echo $HOME')"
  ssh "$HOST" "mkdir -p ~/$DIR/app ~/.config/systemd/user ~/.config/ownband && chmod 700 ~/.config/ownband"
  rsync -az --delete --exclude '.venv' --exclude '__pycache__' \
    pyproject.toml README.md LICENSE src dashboard docs "$HOST:$DIR/app/"
  ssh "$HOST" "cd ~/$DIR/app && if command -v uv >/dev/null; then uv venv -q --allow-existing .venv && \
    uv pip install -q --python .venv/bin/python -e '.[coach]'; else python3 -m venv .venv && \
    .venv/bin/pip install -q -e '.[coach]'; fi"
  sed "s#@APP@#$rhome/$DIR/app#g; s#@DATA@#$rhome/$DIR/data#g" deploy/ownband.service \
    | ssh "$HOST" "cat > ~/.config/systemd/user/ownband.service"
  ssh "$HOST" "systemctl --user daemon-reload && systemctl --user enable -q ownband.service && \
    systemctl --user restart ownband.service"
}

case "${1:-}" in
  --data) push_data ;;
  *)      push_app; push_data ;;
esac
echo "deployed to $HOST:~/$DIR (service: ownband.service on 127.0.0.1)"
