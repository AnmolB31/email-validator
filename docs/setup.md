# Setup — Vali-Mail

## 1. Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| Node.js | 20+ |
| npm | 10+ |
| Git | latest |
| Optional | flyctl, Netlify CLI |

Windows PowerShell examples below.

---

## 2. Local development

### 2.0 PostgreSQL (required for app runtime)

Vali-Mail uses **PostgreSQL** locally and in production. SQLite is only for unit tests.

**Option A — Docker (recommended)**

```powershell
cd "email-validator-poc"
docker compose up -d
```

**Option B — Neon free cloud Postgres** — create a DB at https://neon.tech and paste the URL into `backend/.env` as `DATABASE_URL` (use `postgresql+psycopg://...`).

Full explanation: [`database.md`](./database.md).

### 2.1 Backend

```powershell
cd "email-validator-poc\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify: http://localhost:8000/health → `"database":"postgresql","database_ok":true`

### 2.2 Frontend

```powershell
cd "email-validator-poc\frontend"
npm install
Copy-Item .env.example .env
npm run dev
```

UI: http://localhost:5173

### 2.3 Tests

```powershell
cd "email-validator-poc\backend"
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

---

## 3. Environment variables

### Backend `.env`

```env
APP_ENV=development
FRONTEND_ORIGIN=http://localhost:5173
FRONTEND_ORIGINS=
DATABASE_URL=postgresql+psycopg://vali_mail:vali_mail_dev@localhost:5432/vali_mail
AUTO_CREATE_SCHEMA=false
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=10
SMTP_CHECK_ENABLED=true
SMTP_TIMEOUT_SECONDS=10
DNS_TIMEOUT_SECONDS=3
BULK_MAX_ROWS=1000
BULK_MAX_FILE_MB=5
RATE_LIMIT_PER_MINUTE=120
```

### Frontend `.env`

```env
VITE_API_BASE_URL=http://localhost:8000
```

---

## 4. Production setup (recommended free → scalable)

Full narrative: `../DEPLOY.md`

### 4.1 Push GitHub

```powershell
cd "email-validator-poc"
git add .
git commit -m "chore: prepare production deploy"
git push -u origin main
```

### 4.2 Backend + SQLite volume (Fly.io)

```powershell
cd backend
fly auth login
fly apps create vali-mail-api
fly volumes create vali_mail_data --region bom --size 1
fly secrets set `
  APP_ENV=production `
  SMTP_CHECK_ENABLED=true `
  DATABASE_URL=sqlite:////data/email_validator.db `
  FRONTEND_ORIGIN=https://YOUR-SITE.netlify.app `
  FRONTEND_ORIGINS=https://YOUR-SITE.netlify.app
fly deploy
```

Health: `https://vali-mail-api.fly.dev/health`

### 4.3 Frontend (Netlify)

| Setting | Value |
|---------|--------|
| Base directory | `frontend` |
| Build | `npm run build` |
| Publish | `dist` |
| Env | `VITE_API_BASE_URL=https://vali-mail-api.fly.dev` |

### 4.4 Production database

Postgres is already the default. On Fly/Render/Railway:

1. Attach managed Postgres **or** set `DATABASE_URL` to Neon/RDS
2. Set secrets: `DATABASE_URL`, `AUTO_CREATE_SCHEMA=false`
3. Release command / one-off: `alembic upgrade head`
4. Confirm `/health` shows `database_ok: true`

---

## 5. Post-deploy verification

1. `GET /health` → `healthy`
2. Open Netlify URL → Dashboard loads
3. Verify a known-invalid address (`not-an-email`) → Invalid
4. Upload `samples/demo_emails.csv` → progress → download
5. Confirm CORS (no browser console CORS errors)
6. Confirm rate limit headers on burst (optional)

---

## 6. Secrets hygiene

- Never commit `.env`
- Store prod values in Fly/Netlify secret UI
- Rotate API keys after leaks
- Separate staging and production databases

---

## 7. Team onboarding checklist

- [ ] Clone repo
- [ ] Backend venv + pytest green
- [ ] Frontend `npm run dev` works
- [ ] Read `docs/PRD.md` + `architecture.md`
- [ ] Access to staging hosts (if any)
- [ ] Know where secrets live (password manager / host vault)
