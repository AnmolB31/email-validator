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
SMTP_ON=true
if timeout 6 bash -c 'exec 3<>/dev/tcp/gmail-smtp-in.l.google.com/25' 2>/dev/null; then
  echo "    port 25: OPEN"
else
  SMTP_ON=false
  echo "    port 25: BLOCKED. Mailbox checks are turned off (SMTP_CHECK_ENABLED=false), so"
  echo "    results stop at domain level instead of every address showing Unknown."
  echo "    Check the VPS firewall in hPanel or ask Hostinger support, then set it to true."
fi

# Hostinger limits a VPS to 5 emails a minute. A mailbox check sends no email, but if the
# limit counts connections, bulk lists would come back mostly Unknown: find out now.
if [ "$SMTP_ON" = true ]; then
  echo "==> Checking that port 25 is not rate-limited (12 quick connections)"
  ANSWERED=0
  for _ in $(seq 1 12); do
    if timeout 8 bash -c 'exec 3<>/dev/tcp/gmail-smtp-in.l.google.com/25 && head -n1 <&3 | grep -q ^220' 2>/dev/null; then
      ANSWERED=$((ANSWERED + 1))
    fi
  done
  echo "    ${ANSWERED} of 12 answered"
  if [ "$ANSWERED" -lt 11 ]; then
    echo "    WARNING: port 25 looks rate-limited here. Bulk lists will return many Unknown results."
    echo "    Run the mailbox checks from a VPS without a mail limit before taking customers."
  fi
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
      -e "s|^SMTP_CHECK_ENABLED=.*|SMTP_CHECK_ENABLED=${SMTP_ON}|" \
      .env.example > .env
  chmod 600 .env
  echo "    Admin login: ${ADMIN_EMAIL} / ${ADMIN_PASS}   (saved in .env — keep it safe)"
  echo "    IMPORTANT: back up .env. Losing DATA_ENCRYPTION_KEY makes stored results unreadable."
fi

echo "==> Building and starting"
docker compose up -d --build
echo "==> Done. Open https://${DOMAIN} (the HTTPS certificate can take a minute)."
echo "    Logs: docker compose logs -f api"
VPS_IP="$(curl -fsS4 https://api.ipify.org || echo YOUR_VPS_IP)"
HELO="$(grep '^SMTP_HELO_HOST=' .env | cut -d= -f2)"
echo
echo "==> For mailbox checks that Microsoft 365 and Google answer, set these DNS records:"
echo "    A    ${HELO}  ->  ${VPS_IP}"
echo "    PTR  ${VPS_IP}  ->  ${HELO}   (hPanel → VPS → Settings → Reverse DNS)"
echo "    TXT  ${BASE_DOMAIN}  v=spf1 ip4:${VPS_IP} include:<your email relay> ~all"
echo "    Then check: Admin → Monitoring → Mailbox-check readiness → Run check."
