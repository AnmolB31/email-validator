#!/usr/bin/env bash
# One-time setup on a fresh Hostinger VPS (Ubuntu 22.04/24.04), run as root:
#   git clone <your repo> /opt/vali-mail   (or upload the zip and unzip it there)
#   cd /opt/vali-mail/deploy/hostinger && bash setup.sh app.yourdomain.com admin@yourdomain.com
set -euo pipefail
DOMAIN="${1:?usage: setup.sh <domain> <admin-email>}"
ADMIN_EMAIL="${2:?usage: setup.sh <domain> <admin-email>}"
BASE_DOMAIN="${DOMAIN#*.}"

echo "==> Installing Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi

echo "==> Firewall: SSH, HTTP, HTTPS in; everything out"
if command -v ufw >/dev/null; then
  ufw allow OpenSSH >/dev/null
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  ufw allow 443/udp >/dev/null
  ufw --force enable >/dev/null
fi

echo "==> Checking outbound port 25 (needed for mailbox checks)"
if timeout 6 bash -c 'exec 3<>/dev/tcp/gmail-smtp-in.l.google.com/25' 2>/dev/null; then
  echo "    port 25: OPEN"
else
  echo "    port 25: BLOCKED — the app still works, but results stay 'medium' confidence."
  echo "    Check the VPS firewall in hPanel, or ask Hostinger support."
fi

if [ ! -f .env ]; then
  echo "==> Writing .env with random secrets"
  rnd() { openssl rand -hex 32; }
  ADMIN_PASS="$(openssl rand -base64 18 | tr -d '/+=')Aa1!"
  sed -e "s|^DOMAIN=.*|DOMAIN=${DOMAIN}|" \
      -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rnd)|" \
      -e "s|^JWT_SECRET=.*|JWT_SECRET=$(rnd)|" \
      -e "s|^DATA_ENCRYPTION_KEY=.*|DATA_ENCRYPTION_KEY=$(rnd)|" \
      -e "s|^ENGAGEMENT_WEBHOOK_SECRET=.*|ENGAGEMENT_WEBHOOK_SECRET=$(rnd)|" \
      -e "s|^WEBHOOK_SIGNING_SECRET=.*|WEBHOOK_SIGNING_SECRET=$(rnd)|" \
      -e "s|^SEED_ADMIN_EMAIL=.*|SEED_ADMIN_EMAIL=${ADMIN_EMAIL}|" \
      -e "s|^SEED_ADMIN_PASSWORD=.*|SEED_ADMIN_PASSWORD=${ADMIN_PASS}|" \
      -e "s|^SMTP_HELO_HOST=.*|SMTP_HELO_HOST=mail.${BASE_DOMAIN}|" \
      -e "s|^SMTP_MAIL_FROM=.*|SMTP_MAIL_FROM=verify@${BASE_DOMAIN}|" \
      .env.example > .env
  chmod 600 .env
  echo "    Admin login: ${ADMIN_EMAIL} / ${ADMIN_PASS}   (saved in .env — keep it safe)"
  echo "    IMPORTANT: back up .env. Losing DATA_ENCRYPTION_KEY makes stored results unreadable."
fi

echo "==> Building and starting"
docker compose up -d --build
echo "==> Done. Open https://${DOMAIN} (the HTTPS certificate can take a minute)."
echo "    Logs: docker compose logs -f api"
