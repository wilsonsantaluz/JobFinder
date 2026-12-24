#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) != 0 ]]; then
  echo "Execute com sudo em uma VM Linux com systemd." >&2
  exit 1
fi
for cmd in git python3 systemctl runuser install useradd; do
  command -v "$cmd" >/dev/null || { echo "Dependência ausente: $cmd" >&2; exit 1; }
done
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ necessário"'
REPO=https://github.com/wilsonsantaluz/JobFinder.git
APP=/opt/jobfinder
DATA=/var/lib/jobfinder
umask 022
if [[ -e "$APP" ]]; then
  [[ -d "$APP/.git" ]] || { echo "$APP não é um checkout Git; abortando." >&2; exit 1; }
  [[ $(git -C "$APP" remote get-url origin) == "$REPO" ]] || { echo "Origem diferente; abortando." >&2; exit 1; }
  [[ -z $(git -C "$APP" status --porcelain) ]] || { echo "Checkout tem alterações locais; abortando." >&2; exit 1; }
  [[ $(git -C "$APP" branch --show-current) == main ]] || { echo "Checkout não está em main; abortando." >&2; exit 1; }
  git -C "$APP" pull --ff-only origin main
else
  git clone --branch main "$REPO" "$APP"
fi
cd "$APP"
python3 -m unittest discover -s tests -v
if ! systemctl is-active --quiet jobfinder-dashboard.service; then
  python3 - <<'PY'
import socket
with socket.socket() as s:
    s.bind(("127.0.0.1",18765))
PY
fi
if ! id jobfinder >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "$DATA" --shell /usr/sbin/nologin jobfinder
fi
install -d -m 0750 -o jobfinder -g jobfinder "$DATA"
runuser -u jobfinder -- env PYTHONPATH="$APP" python3 -m jobfinder catalog --db "$DATA/jobfinder.sqlite3" --config "$APP/config/discovery_sources.json" init
# Only JobFinder units are touched. No reverse proxy, firewall or existing sites modified.
install -m 0644 deploy/jobfinder-catalog.service /etc/systemd/system/jobfinder-catalog.service
install -m 0644 deploy/jobfinder-dashboard.service /etc/systemd/system/jobfinder-dashboard.service
systemctl daemon-reload
systemctl enable jobfinder-catalog.service jobfinder-dashboard.service
systemctl restart jobfinder-catalog.service jobfinder-dashboard.service
systemctl is-active jobfinder-catalog.service
systemctl is-active jobfinder-dashboard.service
python3 - <<'PY'
import time,urllib.request
for _ in range(15):
    try:
        with urllib.request.urlopen("http://127.0.0.1:18765/health",timeout=2) as response:
            import json
            assert response.status==200 and json.load(response).get("status")=="ok"
            print("Dashboard: OK")
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Dashboard não respondeu; consulte journalctl -u jobfinder-dashboard")
PY
echo "Use túnel SSH: ssh -N -L 18765:127.0.0.1:18765 USUARIO@VPS"
