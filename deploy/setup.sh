#!/usr/bin/env bash
# Run ON THE SERVER (Ubuntu), from the unpacked package folder:
#   sudo bash deploy/setup.sh your-name.duckdns.org
#
# Shop:  https://<address>/          (public)
# Admin: https://<address>:8443/     (asks for user "admin" and your password)
set -euo pipefail

DOMAIN="${1:-}"
if [[ ! "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]]; then
  echo "Usage: sudo bash deploy/setup.sh <web address, without https://>" >&2
  exit 1
fi
if [[ $EUID -ne 0 ]]; then
  echo "Run this with sudo." >&2
  exit 1
fi
SOURCE="$(cd "$(dirname "$0")/.." && pwd)"

# Amazon's own *.amazonaws.com names cannot get a certificate, so they cannot be used here.
if [[ "$DOMAIN" == *.amazonaws.com ]]; then
  echo "Use your own web address name (for example a duckdns.org one), not the amazonaws.com one." >&2
  exit 1
fi

# A small server has 1 GB of memory; add 1 GB of swap so installing and queries do not run out.
if [[ -z "$(swapon --noheadings)" ]]; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

apt-get update
apt-get install -y python3-venv python3-pip caddy

id shopwise >/dev/null 2>&1 || useradd --system --home /opt/shopwise --shell /usr/sbin/nologin shopwise
mkdir -p /opt/shopwise
cp -r "$SOURCE"/server.py "$SOURCE"/admin "$SOURCE"/store "$SOURCE"/data "$SOURCE"/requirements-server.txt /opt/shopwise/
python3 -m venv /opt/shopwise/venv
/opt/shopwise/venv/bin/pip install --upgrade pip
/opt/shopwise/venv/bin/pip install -r /opt/shopwise/requirements-server.txt
chown -R shopwise:shopwise /opt/shopwise

cat > /etc/systemd/system/shopwise.service <<EOF
[Unit]
Description=Shopwise shop and admin
After=network.target

[Service]
User=shopwise
WorkingDirectory=/opt/shopwise
Environment=TZ=Asia/Kolkata
Environment=SHOPWISE_STORE_URL=https://$DOMAIN
Environment=SHOPWISE_ADMIN_URL=https://$DOMAIN:8443
ExecStart=/opt/shopwise/venv/bin/python -u server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

echo
echo "Choose the admin password (at least 12 characters). It is not shown while you type."
while true; do
  read -rsp "Password: " first; echo
  read -rsp "Again:    " second; echo
  if [[ "$first" != "$second" ]]; then echo "They do not match. Try again."; continue; fi
  if (( ${#first} < 12 )); then echo "Too short. Try again."; continue; fi
  break
done
HASH="$(caddy hash-password --plaintext "$first")"
unset first second

cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
	reverse_proxy 127.0.0.1:8766
}

$DOMAIN:8443 {
	basicauth {
		admin $HASH
	}
	reverse_proxy 127.0.0.1:8765
}
EOF
chmod 640 /etc/caddy/Caddyfile
chown root:caddy /etc/caddy/Caddyfile

systemctl daemon-reload
systemctl enable --now shopwise
systemctl restart shopwise caddy

echo
echo "Done. Give it a minute, then open:"
echo "  Shop:  https://$DOMAIN/"
echo "  Admin: https://$DOMAIN:8443/   (user: admin)"
echo "If a page does not load:  sudo systemctl status shopwise caddy"
