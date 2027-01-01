# LearnSphere — Free production deployment

This guide puts LearnSphere online at **$0/month** with free tiers:

| Part | Service | Cost |
| --- | --- | --- |
| Frontend (React/Vite static site) | Vercel Hobby | Free |
| Backend (FastAPI) | Render free Web Service | Free (sleeps after 15 min idle; first request wakes it) |
| Database | Supabase Postgres free | Free (500 MB) |
| Files | Supabase Storage free | Free (1 GB) |
| AI (optional) | Groq / OpenRouter / Google Gemini free tier, or local Ollama | Free tier |

The local setup is unchanged: SQLite, local files and Ollama still work by default.

## 1. Supabase (database + storage)

1. Create a project at supabase.com.
2. **Database:** open **Connect** → **Session pooler** and copy the URI. Use it as `DATABASE_URL`.
   Add `+psycopg` after `postgresql`, for example:
   `postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`
3. **Storage:** create a **private** bucket named `learnsphere-materials`.
4. **Storage key:** Project Settings → API → copy the `service_role` key. Keep it on the backend only.
5. After the backend starts once (it creates the tables), paste `backend/supabase/security.sql` in the
   SQL Editor and run it. It enables Row Level Security for all tables, including the book library.

### Optional: copy local data

```bash
.venv/Scripts/python.exe backend/scripts/migrate_sqlite_to_postgres.py --dry-run
.venv/Scripts/python.exe backend/scripts/migrate_sqlite_to_postgres.py \
  --target "postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
```

The script reads SQLite only. Existing target rows are skipped. Run `--dry-run` first.
It has not been run against a live Supabase database from this machine.

## 2. Backend on Render

1. Push this repository to GitHub (private recommended).
2. In Render: **New → Blueprint**, pick the repository. Render reads `render.yaml`.
   Or create a **Web Service** manually with:
   - Root directory: repository root
   - Build command: `pip install -r backend/requirements.txt`
   - Start command: `uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
   - Health check path: `/api/health`
   - Python version: `3.12.8` (`PYTHON_VERSION`)
3. Set these environment variables in the Render dashboard:

| Variable | Value |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DEBUG` | `false` |
| `EXPOSE_RESET_TOKEN` | `false` |
| `SECRET_KEY` | long random value (Render `generateValue` can make it) |
| `FRONTEND_URL` | `https://<your-app>.vercel.app` |
| `BACKEND_URL` | `https://<your-api>.onrender.com` |
| `CORS_ORIGINS` | `https://<your-app>.vercel.app` (exact origin, no trailing slash) |
| `DATABASE_URL` | Supabase pooler URI with `postgresql+psycopg://` |
| `SUPABASE_URL` | `https://<ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service role key (secret) |
| `SUPABASE_STORAGE_BUCKET` | `learnsphere-materials` |
| `STORAGE_BACKEND` | `supabase` |
| `ADMIN_EMAILS` | your email for the book admin area |
| `AI_PROVIDER` | `auto` (or `ollama` / `openai`) |
| `OPENAI_BASE_URL` | optional, e.g. `https://api.groq.com/openai/v1` |
| `OPENAI_API_KEY` | optional, your provider key (secret) |
| `OPENAI_MODEL` | optional, e.g. `llama-3.3-70b-versatile` |

The backend refuses to start in production if `SECRET_KEY` is missing or default, `DEBUG=true`,
`EXPOSE_RESET_TOKEN=true`, or `CORS_ORIGINS` is empty or a wildcard. First-user book admin claim is
disabled in production. Admin access comes only from `ADMIN_EMAILS`.

### Cloud AI (optional)

Set `AI_PROVIDER=auto` plus all three `OPENAI_*` values to use any OpenAI-compatible free tier.
Without them, LearnSphere uses Ollama if reachable, else the honest extractive builder. Nothing is
faked. Render cannot reach your local Ollama, so on Render set `OPENAI_*` or accept extractive mode.

## 3. Frontend on Vercel

1. Import the same GitHub repository in Vercel.
2. Root directory: `frontend`. Framework preset: Vite. `frontend/vercel.json` sets build and SPA rewrites.
3. Environment variable: `VITE_API_URL=https://<your-api>.onrender.com` (no trailing slash).
4. Deploy, then copy the Vercel URL into Render's `FRONTEND_URL` and `CORS_ORIGINS`.

## 4. Local check of production guards

```bash
ENVIRONMENT=production DEBUG=false EXPOSE_RESET_TOKEN=false \
SECRET_KEY=<32+ random chars> CORS_ORIGINS=https://example.vercel.app \
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --port 8010
```

## 5. Security checklist

- Never commit `backend/.env` or `frontend/.env`. They are in `.gitignore`.
- Never put `SUPABASE_SERVICE_ROLE_KEY` or AI keys in the frontend.
- Set `ADMIN_EMAILS`; do not enable `ALLOW_ADMIN_CLAIM` in production.
- Rate limits default to 600/min global, 30/min auth and AI, 60/min search, 20/min upload per IP.
- Live Internet Archive results show a download link only for clearly public-domain items.
