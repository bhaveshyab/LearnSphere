# LearnSphere 🦉

**Learn anything. Understand everything.**

LearnSphere turns your own study material — PDFs, EPUB, DOCX, text, Markdown, pasted notes, web pages and
YouTube transcripts — into short, source-grounded courses with an AI tutor, quizzes, flashcards, audio and
study groups. Every important claim in a lesson links back to the real passage it came from.

The design is warm and calm (brown, beige, cream; Nunito; rounded cards; Lumi the owl mascot), and it is
built to be honest: when no AI model is available the app says so, and uses a clearly labelled extractive
builder instead of pretending.

---

## 1. What you get

| Area | What works |
| --- | --- |
| Accounts | Email + password sign-up/sign-in, onboarding, profile, preferences, change password, forgot/reset password (dev reset link when SMTP is off), optional Google sign-in, optional Supabase Auth token exchange |
| Library | Upload PDF/EPUB/DOCX/TXT/MD, paste notes, add web pages and YouTube links, folders, processing progress, preview, passages, reprocess, delete |
| Courses | Generate a course with chapters and lessons from selected documents. Auto / Ollama-only / Extractive modes. Draft → publish → optional public listing in Discover. Edit title/description, delete. Saved Discover and shared courses can be copied into your library. |
| Lessons | Structured lesson (introduction, objectives, explanation, key concepts, examples, application task, takeaways, gaps, notes), citation chips that open the real source passage, bookmarks, notes, practical action with reflection, regenerate with instructions, translate (needs Ollama), mark complete, progress |
| Practice | Scored quizzes (multiple choice, true/false, fill in the blank, short answer, conceptual, application) with check, submit, review and retry-missed. Flashcard decks with spaced repetition (Hard / Good / Easy), due queue, manual cards, mastery |
| Tutor | Conversations scoped to a course, a document, or general questions. Answers cite the passages used. When no model is ready, it shows the most relevant real passages instead of inventing an answer. Answer styles: standard, simple, advanced, example, compare, quiz coach, summarize, define term |
| Audio & voice | Browser narration (Web Speech API) for the whole lesson or one paragraph. Voice questions with speech recognition and spoken answers (browser support permitting). Optional downloadable MP3 with `TTS_PROVIDER=edge` |
| Multilingual | Lessons, translation (needs Ollama), audio voices and interface language setting for English, Tamil, Hindi and German. Interface text is currently English |
| Export & offline | Course to PDF / Markdown / text / JSON / Obsidian ZIP / Readwise CSV. Lesson to Markdown / JSON. Deck to Anki TSV. Notes to MD/JSON. Course to Notion (user token). Installable PWA with app-shell cache; opened lessons and courses are saved in IndexedDB and can be read offline |
| Groups | Create and join groups with invite codes, share courses, shared notes, challenges (minutes, lessons, cards, quizzes) with live progress from real activity, weekly leaderboard, group streak, rotate invite code, leave/delete |
| Dashboard & stats | Daily goal ring, streak, weekly minutes chart, due cards, in-progress courses, recommendation, suggested practical action, recent lessons, subject progress, quiz history, activity history |
| Discover | Curated starter courses + published public courses, search, category, sort, recommendations from interests, save to library |
| Books & Reading | Digital book library with 19 categories, discovery shelves (trending, popular, bestsellers, new, staff picks, hidden gems), search with filters/facets, and a real seed catalog (397 books, including 272 Self-help books across 16 subcategories and 10 dedicated Self-help shelves: Project Gutenberg public-domain EPUBs and Open Library metadata with borrow/buy links). Live, cached, de-duplicated search across Open Library, Project Gutenberg, Google Books and Internet Archive with honest availability labels (full text in app, public-domain EPUB/PDF, borrow, metadata only), subcategory filters and pagination. In-app reader for EPUB and PDF: font size/family, light/sepia/dark themes, line spacing, TOC, in-book search, bookmarks, highlights, notes, last-position restore, reading progress. Private bookshelf (currently reading, want to read, finished, favourites, abandoned, custom collections), reading stats (books, pages, streak, time, monthly goal) and reviews. AI book assistant (ask, chapter/whole-book summary, explain passage, discussion questions, flashcards, quiz, recommendations) grounded in the real book text, with honest extractive fallback and clear summary labels. 18+ age gate for dark romance and erotica, content warnings, hide-adult toggle, separate adult shelves and recommendations. Book admin area for metadata-only entries and licensed EPUB/PDF/TXT uploads with a rights confirmation |
| Book admin | `/books/admin`: first user claims admin (or set `ADMIN_EMAILS`), upload licensed EPUB/PDF/TXT with rights confirmation, add metadata-only books with official borrow/purchase links, edit, replace cover, reprocess, delete, re-seed the catalog |

---

## 2. Tech stack

- **Frontend:** React 18 + TypeScript + Vite + React Router, custom CSS (no UI kit), `lucide-react` icons, PWA manifest + service worker, IndexedDB offline cache.
- **Backend:** FastAPI, SQLAlchemy 2, Pydantic v2, PyJWT, bcrypt, httpx.
- **Database:** SQLite by default (zero setup). PostgreSQL / Supabase through `DATABASE_URL`; vector column type switches to `pgvector` on Postgres.
- **AI:** Ollama-compatible local models (`/api/chat`, `/api/tags`), or any OpenAI-compatible cloud endpoint (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`) for free tiers. Retrieval uses local 384-dimension hashed embeddings + lexical ranking (hybrid), so it works without an embedding model. Optional `OLLAMA_EMBED_MODEL`.
- **Ingestion:** PyMuPDF (PDF), ebooklib + BeautifulSoup (EPUB), python-docx (DOCX), BeautifulSoup + httpx (web), youtube-transcript-api (YouTube captions).
- **Speech:** Browser Web Speech API for narration and STT; optional `edge-tts` for downloadable MP3 (free, no key, needs internet).
- **Exports:** ReportLab (PDF), Markdown, JSON, ZIP (Obsidian), CSV (Readwise), TSV (Anki), Notion API.

---

## 3. Project structure

```
learnsphere/
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app, CORS, routers, SPA serving
│   │   ├── config.py          Settings from backend/.env
│   │   ├── database.py        SQLAlchemy engine/session (SQLite or Postgres)
│   │   ├── models.py          Tables (users, courses, lessons, quizzes, groups, ...)
│   │   ├── schemas.py         Request bodies
│   │   ├── serializers.py     JSON shapes
│   │   ├── security.py        JWT, bcrypt, reset tokens
│   │   ├── deps.py            Auth dependencies and ownership helpers
│   │   ├── routers/           auth, users, documents, courses, tutor, progress, quizzes,
│   │   │                      flashcards, discover, groups, exports, system, stats
│   │   └── services/          ai, rag, documents, courses, quizzes, flashcards, tutor,
│   │                          question_bank, exports, storage, crypto, activity, seed
│   ├── supabase/security.sql  Row Level Security + indexes for Supabase
│   ├── tests/smoke_test.py    End-to-end API smoke test
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── main.tsx, App.tsx  Entry, routes, app shell, mobile bottom nav
│   │   ├── api.ts             Fetch client, downloads, error messages
│   │   ├── auth.tsx           Auth context and route guards
│   │   ├── ui.tsx             Logo, Lumi mascot, toasts, modal, citation chips, helpers
│   │   ├── speech.ts          Narration and voice input
│   │   ├── offline.ts         IndexedDB cache for lessons and courses
│   │   ├── styles.css         Warm palette, responsive layout
│   │   └── pages/             Landing, Auth, Onboarding, Home, Library, Create, Course,
│   │                          Lesson, Quiz, Discover, Tutor, Flashcards, Groups, Profile
│   ├── public/                manifest.webmanifest, sw.js, icon.svg
│   └── .env.example
├── docs/TESTING.md            Test and manual checklist
├── start-backend.cmd          Windows launcher for the API
├── start-frontend.cmd         Windows launcher for the dev web app
└── README.md
```

---

## 4. Quick start (local, zero external services)

Requirements: Python 3.11+ (tested on 3.13), Node 20+ (tested on 24), Git Bash or a normal terminal.

**Windows (double-click or run from the project folder):**

```bat
start-backend.cmd
start-frontend.cmd
```

The first backend start creates `.venv`, installs packages and copies `backend/.env.example` to
`backend/.env`. The first frontend start runs `npm install`.

**Manual (any OS):**

```bash
# 1. Backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements.txt      # Windows
# .venv/bin/python -m pip install -r backend/requirements.txt            # macOS / Linux
cp backend/.env.example backend/.env                                     # then edit SECRET_KEY
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# 2. Web app (dev server, separate terminal)
cd frontend
npm install
npm run dev
```

Open **http://127.0.0.1:5173** for development. API docs: **http://127.0.0.1:8000/docs**.

**Single-server mode (built app served by FastAPI):**

```bash
cd frontend && npm run build && cd ..
# start the backend as above, then open http://127.0.0.1:8000/
```

On first start the backend creates `backend/data/learnsphere.db` and seeds 4 curated Discover courses
(16 lessons). No demo account is created.

### Optional: local AI with Ollama

```bash
ollama pull llama3.2:3b
ollama serve
```

Defaults already point to `http://127.0.0.1:11434` and `llama3.2:3b`. Use the mode selector when you
create a course:

- `auto` — use Ollama when it is reachable and the model is installed; otherwise use the extractive builder.
- `ollama` — require Ollama; fail clearly when it is not ready.
- `extractive` — never call an LLM; build lessons from real source sentences.

Lesson and course badges always say which mode produced them: **AI-generated · Ollama**,
**Mixed · AI + extractive**, **Extractive · no LLM**, or **Curated**.

---

## 5. Implemented vs needs configuration

### Works with no configuration (local SQLite + extractive mode)

- All accounts, onboarding, profile, preferences, reset flow (dev link shown in the UI when SMTP is off)
- Upload, paste, URL and YouTube ingestion; folders; preview and passages
- Course generation in auto/ollama/extractive mode, draft/publish/public, save from Discover
- Lesson citations and source viewer, bookmarks, notes, progress, practical actions, regenerate (extractive), mark complete
- Quizzes, flashcards and spaced repetition, tutor (extractive fallback shows real passages), groups, challenges, leaderboard
- Exports: PDF, Markdown, text, JSON, Obsidian ZIP, Readwise CSV, lesson, Anki, notes
- Dashboard and profile statistics, Discover, PWA install, offline lesson/course copies
- Browser narration and voice input in supported browsers (Chrome, Edge, Safari)
- Books & Reading: seeded real catalog, discovery, search/filters, EPUB reader (Gutenberg downloads on first open) and PDF reader, bookshelf, collections, highlights/notes/bookmarks, stats, reviews, AI book assistant in extractive mode, 18+ age gate, book admin with admin claim

### Works when you set it up

| Feature | What you must configure |
| --- | --- |
| AI-written lessons, quizzes, flashcards and tutor answers | Install and run Ollama, set `OLLAMA_MODEL` (see above) |
| Translation of lessons | Ollama running + model installed (translation is done by the model) |
| Downloadable lesson MP3 | `TTS_PROVIDER=edge` in `backend/.env` (edge-tts is installed; needs internet; text goes to Microsoft's voice service). Without it, the server refuses with a clear message (HTTP 409) and browser narration stays available |
| Notion export | Create a Notion integration, share the parent page with it, paste the token and page id in the export dialog. Optional "remember" stores the token encrypted on the backend (`SECRET_KEY` derives the Fernet key) |
| Google sign-in | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`; authorized redirect URI `<BACKEND_URL>/api/auth/oauth/google/callback`. The button only appears when the server reports it enabled |
| Password reset email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`; set `EXPOSE_RESET_TOKEN=false` in production |
| Supabase Postgres (with pgvector) | Create a project, put the pooler URI in `DATABASE_URL` (e.g. `postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`). The backend enables the `vector` extension and uses a vector column for embeddings |
| Supabase Auth | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` (or JWKS verification). The API accepts Supabase access tokens and exchanges them at `POST /api/auth/supabase`. The frontend does not include a Supabase sign-in UI |
| Supabase Storage | `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET` (fallback to local files if the upload fails) |
| Direct database security (RLS) | Run `backend/supabase/security.sql` in the Supabase SQL Editor after the backend has created the tables |

### Not included (stated honestly)

- **Native Expo mobile app.** The mobile experience is a responsive web app with a bottom navigation bar,
  a centred create button, touch-friendly cards and an installable PWA manifest + service worker. The code is
  organised so a future Expo client can use the same `/api` endpoints, but no React Native / Expo project is
  in this repository. Installing the PWA from the browser (Chrome/Edge: "Install app"; Safari: "Add to Home
  Screen") gives a standalone mobile app experience, and saved lessons work offline.
- **Real-time group chat.** Groups have shared notes, shared courses and challenges, not live chat.
- **OCR for scanned PDFs.** A PDF without a text layer fails with a clear error.
- **Handwriting or drawing input**, payments, general admin panel (book catalog admin exists at `/books/admin`).
- **UI translation.** Language settings affect lesson content, translation, audio and the language sent to
  the tutor; interface labels are in English.
- **Supabase Auth UI in the frontend** (the backend supports exchanging Supabase tokens, see above).

### Important security notes

- The backend connects to Postgres with the `DATABASE_URL` role (service role / postgres), which **bypasses
  Row Level Security**. API ownership checks protect normal traffic. RLS in `backend/supabase/security.sql`
  protects direct Supabase client access. Never put `SUPABASE_SERVICE_ROLE_KEY` in the frontend.
- Change `SECRET_KEY` in production. It signs session tokens and derives the encryption key for stored
  Notion tokens.
- In production set `DEBUG=false`, `ENVIRONMENT=production`, `EXPOSE_RESET_TOKEN=false`, a strict
  `CORS_ORIGINS`, and real SMTP.
- Uploaded files are stored on the backend by default (`backend/data/uploads`) or in Supabase Storage.

---

## 6. Configuration (`backend/.env`)

Copy `backend/.env.example` to `backend/.env`. Main values:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT`, `DEBUG` | `development`, `true` | Dev CORS regex vs strict origins |
| `SECRET_KEY` | dev value | JWT signing and encryption of stored tokens — **change it** |
| `ACCESS_TOKEN_MINUTES` | `10080` | Session length |
| `FRONTEND_URL`, `BACKEND_URL` | `http://127.0.0.1:5173`, `http://127.0.0.1:8000` | Reset links, OAuth redirect, audio links |
| `CORS_ORIGINS` | localhost origins | Used when `DEBUG=false` |
| `DATABASE_URL` | `sqlite:///./data/learnsphere.db` | SQLite or `postgresql+psycopg://...` |
| `AI_GENERATION_MODE` | `auto` | `auto`, `ollama`, `extractive` |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://127.0.0.1:11434`, `llama3.2:3b` | Local LLM |
| `OLLAMA_EMBED_MODEL` | empty | Optional 384-dim embedding model; empty uses built-in hashed embeddings |
| `AI_TIMEOUT_SECONDS` | `180` | LLM request timeout |
| `TTS_PROVIDER` | `browser` | `browser` or `edge` |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_STORAGE_BUCKET`, `STORAGE_BACKEND` | empty / `local` | Supabase database auth/storage |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | empty | Google sign-in |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `EXPOSE_RESET_TOKEN` | empty / `true` | Reset email; dev returns the link when SMTP is off |
| `UPLOAD_DIR`, `AUDIO_DIR`, `MAX_UPLOAD_MB` | `./data/...`, `30` | File storage and limit |
| `ADMIN_EMAILS`, `MAX_BOOK_UPLOAD_MB` | empty, `80` | Book admin emails (empty = first user can claim once); max size of an uploaded book file |

Frontend: copy `frontend/.env.example` to `frontend/.env` only if the API is on a different origin
(`VITE_API_URL=https://api.example.com`). Leave it empty for same-origin or the Vite dev proxy.

---

## 7. Testing

See **[docs/TESTING.md](docs/TESTING.md)**. Short version:

```bash
.venv/Scripts/python.exe backend/tests/smoke_test.py     # must end with ALL SMOKE CHECKS PASSED
cd frontend && npm run build                              # type check + production build
```

---

## 8. API overview

All routes are under `/api` and return JSON. Authenticated routes need `Authorization: Bearer <token>`.
Interactive docs: `http://127.0.0.1:8000/docs`.

- **Auth:** `POST /auth/register`, `/auth/login`, `/auth/forgot-password`, `/auth/reset-password`,
  `/auth/supabase`; `GET /auth/me`, `/auth/status`, `/auth/oauth/google/start`, `/auth/oauth/google/callback`
- **Users:** `GET/PATCH /users/me`, `POST /users/onboarding`, `PUT /users/preferences`,
  `POST /users/change-password`, `GET/POST/DELETE /users/goals`
- **Documents:** `GET /documents`, `POST /documents/upload` (multipart), `POST /documents/paste`,
  `POST /documents/url`, `GET/PATCH/DELETE /documents/{id}`, `POST /documents/{id}/reprocess`,
  `GET /documents/{id}/chunks`, `GET /chunks/{id}`, folders `GET/POST /folders`, `DELETE /folders/{id}`
- **Courses:** `POST /courses/generate` (202, runs in background), `GET /courses`, `GET /courses/{id}`,
  `PATCH/DELETE /courses/{id}`, `POST /courses/{id}/save`, chapters, lessons `GET/PATCH /lessons/{id}`,
  `POST /lessons/{id}/regenerate`, `POST /lessons/{id}/translate`
- **Tutor:** `GET/POST /tutor/conversations`, `GET/PATCH/DELETE /tutor/conversations/{id}`,
  `POST /tutor/conversations/{id}/messages`, `POST /tutor/quick`
- **Progress:** `POST /progress/lessons/{id}`, `POST /actions/{id}/complete`,
  `GET/POST /notes`, `PATCH/DELETE /notes/{id}`, `POST /lessons/{id}/bookmarks`, `DELETE /bookmarks/{id}`
- **Quizzes:** `POST /quizzes/generate`, `GET /quizzes`, `GET/DELETE /quizzes/{id}`,
  `POST /quizzes/{id}/check`, `POST /quizzes/{id}/submit`, `POST /quizzes/{id}/retry`
- **Flashcards:** `GET/POST /decks`, `POST /decks/generate`, `GET/PATCH/DELETE /decks/{id}`,
  `POST /decks/{id}/cards`, `PATCH/DELETE /cards/{id}`, `GET /flashcards/due`, `POST /flashcards/{id}/review`
- **Discover:** `GET /discover?q=&category=&sort=`
- **Groups:** `GET/POST /groups`, `POST /groups/join`, `GET/PATCH/DELETE /groups/{id}`,
  `POST /groups/{id}/rotate-invite`, `POST /groups/{id}/leave`, `POST /groups/{id}/courses`,
  `DELETE /groups/{id}/courses/{share_id}`, `POST/PATCH/DELETE /groups/{id}/notes`,
  `POST/DELETE /groups/{id}/challenges`
- **Exports:** `GET /exports/course/{id}?format=md|txt|json|pdf|zip|readwise`,
  `GET /exports/lesson/{id}?format=md|txt|json`, `GET /exports/decks/{id}/anki`,
  `GET /exports/notes?format=md|json`, `POST/GET/DELETE /exports/notion`
- **System & stats:** `GET /system/status`, `/integrations/status`, `/audio/status`,
  `GET/POST /audio/lessons/{id}`, `GET /audio/assets/{id}/file?token=`, `GET /stats/dashboard`,
  `GET /stats/profile`

---

## 8b. Production deployment (free tier)

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full guide. In short: Vercel (frontend), Render free
Web Service (backend), Supabase Postgres (database) and Supabase Storage (files), with optional
OpenAI-compatible cloud AI (Groq, OpenRouter, Gemini free tiers) when local Ollama is not reachable.

- `render.yaml` defines the backend service and environment variables.
- `frontend/vercel.json` defines the frontend build and SPA rewrites.
- `backend/scripts/migrate_sqlite_to_postgres.py` copies local data to Supabase (read-only on SQLite).
- `backend/supabase/security.sql` enables Row Level Security for all tables, including the book library.
- Production refuses unsafe settings: default `SECRET_KEY`, `DEBUG=true`, `EXPOSE_RESET_TOKEN=true`, or
  empty/wildcard `CORS_ORIGINS`. First-user admin claim is off in production; use `ADMIN_EMAILS`.

## 9. Data and privacy

- Your documents, courses, notes and progress belong to your account. Other users cannot read or delete them.
- Shared group courses are readable by group members; public published courses are readable by any signed-in
  user in Discover. Saved copies are private again.
- The tutor sends only the retrieved source passages and your question to the local Ollama model. Personal
  notes are not sent to the model.
- With `TTS_PROVIDER=edge`, lesson narration text is sent to Microsoft's online voice service.
- With Notion export, course content is sent to Notion using the token you provide.
- Media files and AI output are never faked. Citations point to real stored passages; the extractive mode is
  always labelled.
