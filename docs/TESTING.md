# LearnSphere testing guide

## 1. Backend smoke test (no Ollama needed)

The smoke test starts the FastAPI app against a temporary SQLite database and temporary upload
folders. It sets `AI_GENERATION_MODE=extractive` and points `OLLAMA_BASE_URL` at a closed port, so
it is fast and deterministic and checks the honest fallback paths too.

From the project root (Git Bash on Windows):

```bash
.venv/Scripts/python.exe backend/tests/smoke_test.py
```

On macOS/Linux use `.venv/bin/python backend/tests/smoke_test.py`.

The last line must be `ALL SMOKE CHECKS PASSED`.

What it covers (real HTTP calls through FastAPI `TestClient`):

- health, system status, database mode
- register, login, bad password rejection, `/auth/me`, protected route without a token
- onboarding, preferences, forgot/reset password (dev reset token)
- TXT upload and processing, folder create, paste notes, rename
- course generation (extractive), course detail, lesson detail, next-lesson link, cited chunk is real
- progress update and completion, bookmark, note create/list/update
- lesson regenerate (extractive) and translate (clear failure when no model)
- tutor conversation, message (extractive fallback), history, quick ask from a lesson
- quiz generate, answers hidden, check, submit, retry, list
- flashcards generate, due queue, review rating, add card, deck detail
- exports: Markdown, text, JSON, PDF, Obsidian ZIP, Readwise CSV, lesson, Anki, notes
- study groups: create, share course, group note, challenge progress from real activity, join by code, shared access
- Discover: list, save curated course, quiz from the saved course (built from lesson text)
- publish publicly, public course appears in Discover
- audio: browser mode status and honest refusal (409) for server MP3 generation
- dashboard and profile stats from real activity, integrations status
- ownership isolation: other user cannot delete a course or read a document
- delete own course

## 2. Frontend check

```bash
cd frontend
npm run build
```

This runs `tsc --noEmit` (type check) and `vite build`. The output goes to `frontend/dist`, which the
FastAPI server serves at `http://127.0.0.1:8000/` when it exists.

For live development use `npm run dev` (proxies `/api` to `http://127.0.0.1:8000`).

## 3. Manual checklist (with both servers running)

1. Open `http://127.0.0.1:5173` (dev) or `http://127.0.0.1:8000` (built app). Register a new account.
2. Finish onboarding (interests, goal, style, level, daily goal, language).
3. Library → Add material → upload a PDF/TXT or paste notes. Wait for status `ready`.
4. Select the document → Create course. Watch progress. Open the course.
5. Open a lesson. Click a citation chip → the source passage opens. Add a bookmark and a note.
   Click "Play narration" (Chrome/Edge/Safari). Ask Lumi a question (text or Voice).
6. Mark the lesson complete. Return to the course → Build a quiz → answer, check, submit, retry missed.
7. Build flashcards → review due cards with Hard/Good/Easy. Export the deck for Anki.
8. Discover → save a curated course → open its quiz.
9. Export the course as PDF / Markdown / Obsidian ZIP / Readwise CSV. Try "Send to Notion" (needs a token).
10. Groups → create a group → copy the invite code → share a course → start a challenge →
    complete a lesson → progress goes up. Join from a second account with the invite code.
11. Profile → edit name and bio, change preferences, check Connected tools.
12. Refresh offline: open a course and a lesson, switch the browser to offline, reload the lesson.
    The saved copy opens with an "Offline copy" flag. API actions say when they need a connection.
13. Books → confirm 19 categories and discovery shelves load with real books. Open a Project Gutenberg
    book → Start reading → the EPUB downloads on first open and the reader shows chapters, TOC, search,
    settings (theme, font size/family, line spacing). Select text → highlight, note, explain, ask or
    make flashcards. Reload the reader → last position, highlights and bookmarks are restored.
14. Books → open an Open Library (copyrighted) book → it is metadata-only with official borrow/buy links;
    the AI assistant says the full text is not hosted. Books admin → upload a licensed EPUB or PDF with
    the rights box ticked → it opens in the reader. Add a metadata-only entry there too.
15. Bookshelf → move books between shelves, favourite, create a collection, check stats and monthly goal.
    Adult categories are hidden until the 18+ gate is confirmed in Bookshelf; then hide them again there.

## 4. With Ollama (optional)

```bash
ollama pull llama3.2:3b
ollama serve
```

Then create a course with mode `auto` or `ollama`. Lessons made by the model show the badge
"AI-generated · Ollama" and the course shows the generation note. If the model fails for a lesson,
that lesson falls back to the extractive builder and the course is labelled "Mixed".

## 5. With real files

- PDF text extraction: PyMuPDF (`fitz`). Scanned PDFs without a text layer fail with a clear message.
- EPUB: ebooklib + BeautifulSoup. DOCX: python-docx. MD/TXT: plain read.
- Web pages: httpx + BeautifulSoup (main text). YouTube: `youtube-transcript-api` (captions required).
- Test font handling: upload a PDF with English text first, then try a scanned PDF to see the error.

## 6. Known limits

- `.doc` (old Word) is not supported — save as `.docx`.
- YouTube without captions cannot be read; the document fails with a clear error.
- Voice input and browser narration depend on the browser (Chrome, Edge and Safari work best).
- Server MP3 generation needs `TTS_PROVIDER=edge` and internet access.
- Translation needs Ollama; it fails with HTTP 503 when no model is available.
- Notion export needs a user-supplied integration token and a parent page shared with the integration.
- Books discovery expansion: run `.venv/Scripts/python.exe backend/scripts/verify_discovery.py` with the backend on port 8000. It checks the 16 Self-help subcategories, 10 Self-help shelves, catalogue search and pagination, book details, EPUB download, honest availability labels, live search across Open Library / Project Gutenberg / Google Books / Internet Archive (cached, de-duplicated) and graceful provider failure. Rebuild the real seed data with `backend/scripts/fetch_selfhelp_seed.py`.
- Books: copyrighted books (Open Library seed entries) are metadata-only. LearnSphere shows official
  borrow/buy links and never hosts their text. Project Gutenberg EPUBs download on first open, so the
  first open needs internet access. Book AI answers use Ollama when it is running; without it the app shows
  real passages, extractive summaries and locally built questions instead of invented text.
- PDF highlights and notes use the selectable page-text panel below the page image; the page image
  itself is not annotated. Scanned PDFs without a text layer cannot be searched or highlighted.
- The book admin is reached in the app at `/books/admin`. With `ADMIN_EMAILS` empty, the first signed-in
  user can claim admin once — use this only on a private instance, or set `ADMIN_EMAILS` in `backend/.env`.
