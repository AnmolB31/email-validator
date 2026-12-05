> **Free public deployment (Netlify + Render + Neon + Brevo): see [DEPLOY_FREE.md](DEPLOY_FREE.md).**
> The Fly.io guide below is older; Fly.io no longer has a free plan for new accounts.

# Deploy Vali-Mail (full stack, free) — FE + BE + SQLite

Public share URL = **Netlify** frontend.  
API + persistent SQLite = **Fly.io** (volume).  
All features stay on, including SMTP.

```
Browser → Netlify (React) → Fly.io (FastAPI + SQLite on volume)
```

| Layer | Free host | Sign up |
|-------|-----------|---------|
| Frontend | **Netlify** | https://app.netlify.com |
| Backend | **Fly.io** | https://fly.io |
| SQLite DB | **Fly Volume** (file on disk) | same Fly app |
| Optional hosted SQLite | **Turso** | https://turso.tech |

---

## 0. Push to GitHub first

```powershell
cd "c:\Users\AnmolBhoyar\OneDrive - NewRocket\Desktop\Personal\POC for presentation\email-validator-poc"
git init
git add .
git commit -m "Vali-Mail ready for deploy"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/email-validator.git
git push -u origin main
```

Install Fly CLI: https://fly.io/docs/hands-on/install-flyctl/  
Then: `fly auth login`

---

## 1. Backend + SQLite on Fly.io

From the `backend` folder:

```powershell
cd backend
fly launch --name vali-mail-api --region bom --no-deploy
```

Create a persistent volume for SQLite (keeps DB across restarts):

```powershell
fly volumes create vali_mail_data --region bom --size 1
```

Create `backend/fly.toml` if launch did not (adjust app name):

```toml
app = "vali-mail-api"
primary_region = "bom"

[build]
  builder = "paketobuildpacks/builder:base"

[env]
  APP_ENV = "production"
  SMTP_CHECK_ENABLED = "true"
  DATABASE_URL = "sqlite:////data/email_validator.db"
  PORT = "8080"

[http_service]
  internal_port = 8080
  force_https = true
  auto_stop_machines = true
  auto_start_machines = true
  min_machines_running = 0

[[mounts]]
  source = "vali_mail_data"
  destination = "/data"

[[vm]]
  memory = "512mb"
  cpu_kind = "shared"
  cpus = 1
```

Set secrets (CORS after Netlify exists — use placeholder first):

```powershell
fly secrets set FRONTEND_ORIGIN=https://YOUR-SITE.netlify.app FRONTEND_ORIGINS=https://YOUR-SITE.netlify.app SMTP_CHECK_ENABLED=true DATABASE_URL=sqlite:////data/email_validator.db APP_ENV=production
```

Procfile / start (Fly needs a start command). Add `backend/Dockerfile` for reliability:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8080
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
```

Deploy:

```powershell
fly deploy
```

API URL: `https://vali-mail-api.fly.dev`  
Health: `https://vali-mail-api.fly.dev/health`

SQLite file lives at `/data/email_validator.db` on the volume — **persistent**.

---

## 2. Frontend on Netlify

1. https://app.netlify.com → **Add new site → Import from Git** → same repo  
2. Settings:

| Field | Value |
|--------|--------|
| Base directory | `frontend` |
| Build command | `npm run build` |
| Publish directory | `dist` |

3. Env var:

| Key | Value |
|-----|--------|
| `VITE_API_BASE_URL` | `https://vali-mail-api.fly.dev` |

4. Deploy → copy URL, e.g. `https://vali-mail.netlify.app`

---

## 3. Finish CORS on Fly

```powershell
fly secrets set FRONTEND_ORIGIN=https://vali-mail.netlify.app FRONTEND_ORIGINS=https://vali-mail.netlify.app
```

Open the Netlify URL and verify emails (SMTP stays enabled).

**Share only:** `https://YOUR-SITE.netlify.app`

---

## Optional: hosted SQLite (Turso) instead of Fly volume

1. https://turso.tech → create DB → copy URL + token  
2. Add to backend: `pip install sqlalchemy-libsql` (and pin in requirements)  
3. Set:

```text
DATABASE_URL=sqlite+libsql://YOUR-DB.turso.io/?authToken=YOUR_TOKEN
```

Use this if you prefer cloud SQLite separate from the API host. Fly volume needs **no code change**.

---

## Alternative free sources (same roles)

| Role | Alternatives |
|------|----------------|
| Frontend | Cloudflare Pages https://pages.cloudflare.com · Vercel https://vercel.com |
| Backend | Render https://render.com · Railway https://railway.app · Koyeb https://koyeb.com |
| DB | Turso https://turso.tech · Neon https://neon.tech (Postgres) · Supabase https://supabase.com |

For **one free VM** (BE + SQLite file + full outbound): Oracle Cloud Always Free https://www.oracle.com/cloud/free/

---

## Checklist

- [ ] GitHub pushed  
- [ ] Fly API `/health` OK  
- [ ] Fly volume mounted → SQLite persists  
- [ ] `SMTP_CHECK_ENABLED=true`  
- [ ] Netlify built with `VITE_API_BASE_URL` = Fly URL  
- [ ] Fly `FRONTEND_ORIGIN(S)` = Netlify URL  
- [ ] Share Netlify URL only  
