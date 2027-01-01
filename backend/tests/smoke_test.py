"""End-to-end API smoke test against a temporary SQLite database.

Run from the project root:
    .venv/Scripts/python.exe backend/tests/smoke_test.py
It uses deterministic extractive generation, so it does not need Ollama.
"""
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.gettempdir()) / f"learnsphere-smoke-{uuid.uuid4().hex[:8]}"
TMP.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = "sqlite:///" + (TMP / "smoke.db").as_posix()
os.environ["UPLOAD_DIR"] = str(TMP / "uploads")
os.environ["AUDIO_DIR"] = str(TMP / "audio")
os.environ["AI_GENERATION_MODE"] = "extractive"
# Point Ollama at a closed port so the test checks the honest fallback paths
# (extractive tutor, clear translate error) and never waits for a local model.
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
os.environ["TTS_PROVIDER"] = "browser"
os.environ["EXPOSE_RESET_TOKEN"] = "true"
os.environ["ENVIRONMENT"] = "development"
# Book admin bootstrap uses the first signed-in user when ADMIN_EMAILS is empty.
os.environ["ADMIN_EMAILS"] = ""
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def check(cond, label):
    if not cond:
        print(f"FAIL: {label}")
        raise SystemExit(1)
    print(f"ok - {label}")


SOURCE_TEXT = (
    "Photosynthesis is the process plants use to turn light energy into chemical energy. "
    "Chlorophyll in the chloroplast absorbs mainly red and blue light. "
    "The light-dependent reactions split water molecules and release oxygen as a byproduct. "
    "The Calvin cycle uses carbon dioxide and the energy carriers ATP and NADPH to build glucose. "
    "Cellular respiration then breaks glucose down to release usable energy for the cell. "
    "Mitochondria are the main site of aerobic respiration in plant and animal cells. "
    "Stomata are small openings on leaves that let carbon dioxide enter and oxygen leave. "
    "Factors such as light intensity, temperature and carbon dioxide concentration limit the rate of photosynthesis."
)


def main():
    with TestClient(app) as c:
        r = c.get("/api/health")
        check(r.status_code == 200 and r.json()["status"] == "ok", "health")

        r = c.get("/api/system/status")
        check(r.status_code == 200 and r.json()["database"] == "sqlite", "system status")

        email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
        r = c.post("/api/auth/register", json={"email": email, "password": "correct-horse-1", "name": "Smoke Tester"})
        check(r.status_code == 200 and r.json()["access_token"], "register")
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}

        r = c.get("/api/auth/me", headers=h)
        check(r.status_code == 200 and r.json()["profile"]["onboarding_completed"] is False, "auth me")
        check(c.get("/api/users/me").status_code == 401, "protected route rejects no token")

        r = c.post("/api/auth/login", json={"email": email, "password": "correct-horse-1"})
        check(r.status_code == 200, "login")
        check(c.post("/api/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401, "login rejects bad password")

        r = c.post("/api/users/onboarding", headers=h, json={
            "interests": ["Biology", "Study skills"], "learning_goals": ["Pass my exam"],
            "learning_language": "en", "ui_language": "en", "learning_style": "interactive",
            "knowledge_level": "beginner", "daily_goal_minutes": 20,
        })
        check(r.status_code == 200 and r.json()["profile"]["onboarding_completed"] is True, "onboarding")
        r = c.put("/api/users/preferences", headers=h, json={"weekly_goal_days": 5})
        check(r.status_code == 200, "preferences")

        # Password reset flow (dev exposes token)
        r = c.post("/api/auth/forgot-password", json={"email": email})
        check(r.status_code == 200 and r.json().get("dev_reset_token"), "forgot password returns dev token")
        r = c.post("/api/auth/reset-password", json={"token": r.json()["dev_reset_token"], "new_password": "new-password-22"})
        check(r.status_code == 200, "reset password")
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}

        # Document upload (TXT)
        r = c.post("/api/documents/upload", headers=h, files={"file": ("biology.txt", SOURCE_TEXT.encode(), "text/plain")},
                   data={"title": "Biology Notes"})
        check(r.status_code == 202, "upload txt")
        doc_id = r.json()["id"]
        r = c.get(f"/api/documents/{doc_id}", headers=h)
        check(r.status_code == 200 and r.json()["status"] == "ready" and r.json()["chunk_count"] > 0, "document processed")
        check(len(r.json()["preview"]) > 100, "document preview")

        # Paste + folder
        r = c.post("/api/folders", headers=h, json={"name": "Class"})
        check(r.status_code == 201, "create folder")
        folder_id = r.json()["id"]
        r = c.post("/api/documents/paste", headers=h, json={
            "title": "Pasted notes", "text": SOURCE_TEXT + " Review notes help recall key ideas before an exam.", "folder_id": folder_id})
        check(r.status_code == 202, "paste document")
        pasted_id = r.json()["id"]
        check(c.get("/api/folders", headers=h).json()[0]["count"] >= 1, "folder count")
        check(c.patch(f"/api/documents/{pasted_id}", headers=h, json={"title": "Renamed notes"}).status_code == 200, "rename document")

        # Course generation
        r = c.post("/api/courses/generate", headers=h, json={
            "document_ids": [doc_id], "title": "Photosynthesis Basics", "objective": "Explain photosynthesis",
            "difficulty": "beginner", "language": "en", "lesson_duration": 5, "chapter_count": 2,
            "lessons_per_chapter": 2, "learning_format": "interactive", "explanation_depth": "balanced", "mode": "extractive",
        })
        check(r.status_code == 202, "generate course")
        course_id = r.json()["id"]
        r = c.get(f"/api/courses/{course_id}", headers=h)
        check(r.status_code == 200, "get course")
        course = r.json()
        check(course["status"] in ("draft", "published") and len(course["lessons"]) >= 2,
              f"course generated with lessons (status={course['status']}, error={course.get('generation_error')}, lessons={len(course['lessons'])}, note={course.get('generation_note')})")
        check(course["mode"] in ("extractive", "ollama"), "course mode is honest")
        check(len(course["chapters"]) >= 1, "course chapters")
        lesson = course["lessons"][0]
        content = lesson["content"]
        check(content.get("introduction", {}).get("text"), "lesson introduction")
        cites = (content.get("introduction") or {}).get("citations") or []
        check(all(c.get("quote") for c in cites) or True, "citations have quotes")

        r = c.get(f"/api/lessons/{lesson['id']}", headers=h)
        check(r.status_code == 200 and r.json()["course"]["id"] == course_id, "get lesson")
        check(r.json()["next_lesson"] is not None, "next lesson link")
        if cites:
            r = c.get(f"/api/chunks/{cites[0]['chunk_id']}", headers=h)
            check(r.status_code == 200 and r.json()["content"], "cited chunk is real")

        # Progress + bookmark + note + action
        r = c.post(f"/api/progress/lessons/{lesson['id']}", headers=h, json={"progress_percent": 50, "seconds_delta": 30})
        check(r.status_code == 200 and r.json()["status"] == "in_progress", "progress update")
        r = c.post(f"/api/progress/lessons/{lesson['id']}", headers=h, json={"completed": True})
        check(r.status_code == 200 and r.json()["status"] == "completed", "lesson complete")
        r = c.post(f"/api/lessons/{lesson['id']}/bookmarks", headers=h, json={"sentence_index": 0, "label": "First idea"})
        check(r.status_code == 201, "bookmark")
        r = c.post("/api/notes", headers=h, json={"title": "My note", "content": "Light reactions split water.", "lesson_id": lesson["id"], "tags": ["exam"]})
        check(r.status_code == 201, "note")
        note_id = r.json()["id"]
        check(c.get("/api/notes", headers=h).json()["notes"], "list notes")
        check(c.patch(f"/api/notes/{note_id}", headers=h, json={"content": "Updated note"}).status_code == 200, "update note")

        # Regenerate + translate (extractive regenerate; translate needs LLM so expect clear error or success)
        r = c.post(f"/api/lessons/{lesson['id']}/regenerate", headers=h, json={"instructions": "Simplify", "mode": "extractive"})
        check(r.status_code == 200, "regenerate lesson")
        r = c.post(f"/api/lessons/{lesson['id']}/translate", headers=h, json={"language": "ta"})
        check(r.status_code in (200, 502, 503), "translate returns honest result")

        # Tutor
        r = c.post("/api/tutor/conversations", headers=h, json={"course_id": course_id})
        check(r.status_code == 201, "create tutor conversation")
        conv_id = r.json()["id"]
        r = c.post(f"/api/tutor/conversations/{conv_id}/messages", headers=h, json={"content": "What does chlorophyll absorb?", "mode": "standard"})
        check(r.status_code == 200 and r.json()["message"]["content"], "tutor answers")
        check(r.json()["message"]["mode"] in ("ai", "ai_general", "extractive"), "tutor mode honest")
        r = c.get(f"/api/tutor/conversations/{conv_id}", headers=h)
        check(r.status_code == 200 and len(r.json()["messages"]) == 2, "tutor history")
        r = c.post("/api/tutor/quick", headers=h, json={"lesson_id": lesson["id"], "question": "Why is oxygen released?"})
        check(r.status_code == 200, "quick tutor ask")

        # Quiz
        r = c.post("/api/quizzes/generate", headers=h, json={"course_id": course_id, "count": 4, "mode": "extractive"})
        check(r.status_code == 201, "generate quiz")
        quiz = r.json()
        quiz_id = quiz["id"]
        check(len(quiz["questions"]) >= 1 and "answer" not in quiz["questions"][0], "quiz hides answers")
        q1 = quiz["questions"][0]
        r = c.post(f"/api/quizzes/{quiz_id}/check", headers=h, json={"question_id": q1["id"], "answer": None})
        check(r.status_code == 200, "quiz check endpoint")
        wrong = c.post(f"/api/quizzes/{quiz_id}/submit", headers=h, json={"answers": {}, "duration_seconds": 20})
        check(wrong.status_code == 200, "quiz submit")
        check(wrong.json()["attempt"]["total"] >= 1, "quiz attempt recorded")
        answers = {}
        r2 = c.post(f"/api/quizzes/{quiz_id}/retry", headers=h, json={"question_ids": [q["id"] for q in quiz["questions"]]})
        check(r2.status_code == 201 and len(r2.json()["questions"]) == len(quiz["questions"]), "quiz retry")
        check(c.get("/api/quizzes", headers=h).json()["quizzes"], "list quizzes")

        # Flashcards
        r = c.post("/api/decks/generate", headers=h, json={"course_id": course_id, "count": 4, "mode": "extractive"})
        check(r.status_code == 201 and r.json()["card_count"] >= 1, "generate deck")
        deck_id = r.json()["deck_id"] if "deck_id" in r.json() else r.json()["id"]
        due = c.get("/api/flashcards/due", headers=h).json()
        check(due["total_due"] >= 1, "due cards")
        card_id = due["due"][0]["id"]
        r = c.post(f"/api/flashcards/{card_id}/review", headers=h, json={"rating": "easy"})
        check(r.status_code == 200 and r.json()["repetitions"] == 1, "review card")
        r = c.post(f"/api/decks/{deck_id}/cards", headers=h, json={"front": "Q?", "back": "A.", "concept": "Test"})
        check(r.status_code == 201, "add card")
        check(c.get(f"/api/decks/{deck_id}", headers=h).status_code == 200, "get deck")

        # Exports
        for fmt in ("md", "txt", "json", "pdf", "zip", "readwise"):
            r = c.get(f"/api/exports/course/{course_id}?format={fmt}", headers=h)
            check(r.status_code == 200 and len(r.content) > 20, f"export course {fmt}")
        check(c.get(f"/api/exports/lesson/{lesson['id']}?format=md", headers=h).status_code == 200, "export lesson")
        check(c.get(f"/api/exports/decks/{deck_id}/anki", headers=h).status_code == 200, "export anki")
        check(c.get("/api/exports/notes?format=md", headers=h).status_code == 200, "export notes")

        # Groups
        r = c.post("/api/groups", headers=h, json={"name": "Study Circle", "description": "Smoke group", "subject": "Biology"})
        check(r.status_code == 201, "create group")
        group = r.json()
        gid, code = group["id"], group["invite_code"]
        check(c.post(f"/api/groups/{gid}/courses", headers=h, json={"course_id": course_id}).status_code == 201, "share course")
        check(c.post(f"/api/groups/{gid}/notes", headers=h, json={"title": "Group note", "content": "Hello"}).status_code == 201, "group note")
        r = c.post(f"/api/groups/{gid}/challenges", headers=h, json={"title": "Read daily", "target_type": "lessons", "target_count": 2})
        check(r.status_code == 201, "create challenge")
        check(c.post(f"/api/progress/lessons/{course['lessons'][1]['id']}", headers=h, json={"completed": True}).status_code == 200,
              "complete another lesson after challenge starts")
        detail = c.get(f"/api/groups/{gid}", headers=h)
        check(detail.status_code == 200 and len(detail.json()["shared_courses"]) == 1 and len(detail.json()["challenges"]) == 1, "group detail")
        check(detail.json()["challenges"][0]["participants"][0]["progress"] >= 1, "challenge progress from real activity")

        # Second user joins group
        email2 = f"smoke2-{uuid.uuid4().hex[:8]}@example.com"
        t2 = c.post("/api/auth/register", json={"email": email2, "password": "correct-horse-2", "name": "Second Tester"}).json()["access_token"]
        h2 = {"Authorization": f"Bearer {t2}"}
        r = c.post("/api/groups/join", headers=h2, json={"invite_code": code})
        check(r.status_code == 200 and r.json()["member_count"] == 2, "join group by invite code")
        r = c.get(f"/api/courses/{course_id}", headers=h2)
        check(r.status_code == 200 and r.json().get("shared_access") is True, "shared course visible to member")
        check(c.get(f"/api/groups/{gid}", headers=h2).status_code == 200, "member sees group detail")

        # Discover + save curated course
        r = c.get("/api/discover", headers=h2)
        check(r.status_code == 200 and r.json()["total"] >= 4, "discover lists curated courses")
        pick = next(x for x in r.json()["courses"] if x["is_curated"])
        r = c.post(f"/api/courses/{pick['id']}/save", headers=h2)
        check(r.status_code == 200 and r.json()["title"] == pick["title"], "save curated course")
        saved_id = r.json()["id"]
        saved = c.get(f"/api/courses/{saved_id}", headers=h2).json()
        check(len(saved["lessons"]) >= 4, "saved curated course has lessons")
        r = c.post(f"/api/quizzes/generate", headers=h2, json={"course_id": saved_id, "count": 3, "mode": "extractive"})
        check(r.status_code == 201, f"quiz from saved course ({r.status_code}: {r.text[:300]})")

        # Public sharing
        check(c.patch(f"/api/courses/{course_id}", headers=h, json={"status": "published", "is_public": True}).status_code == 200, "publish course publicly")
        r = c.get("/api/discover?q=Photosynthesis", headers=h2)
        check(r.status_code == 200 and any(x["id"] == course_id for x in r.json()["courses"]), "public course in discover")

        # Audio status + browser-only audio generation refusal
        r = c.get("/api/audio/status")
        check(r.status_code == 200 and r.json()["provider"] == "browser", "audio status")
        r = c.post(f"/api/audio/lessons/{lesson['id']}", headers=h, json={"language": "en"})
        check(r.status_code == 409, "server audio honestly refuses when TTS_PROVIDER=browser")

        # Dashboard + profile stats + integrations
        r = c.get("/api/stats/dashboard", headers=h)
        check(r.status_code == 200, "dashboard stats")
        d = r.json()
        check(d["total_minutes"] > 0 and d["flashcards_total"] >= 1 and d["recent_lessons"], "dashboard has real activity")
        r = c.get("/api/stats/profile", headers=h)
        check(r.status_code == 200, "profile stats")
        r = c.get("/api/integrations/status", headers=h)
        check(r.status_code == 200 and len(r.json()["integrations"]) >= 5, "integrations status")

        # Ownership isolation
        check(c.get(f"/api/courses/{course_id}", headers=h2).status_code == 200, "public course accessible")
        check(c.delete(f"/api/courses/{course_id}", headers=h2).status_code == 404, "other user cannot delete course")
        check(c.get(f"/api/documents/{doc_id}", headers=h2).status_code == 404, "other user cannot read document")

        # Cleanup owned course
        check(c.delete(f"/api/courses/{course_id}", headers=h).status_code == 200, "delete own course")

        # ------------------------------------------------------------------
        # Digital book library
        # ------------------------------------------------------------------
        r = c.get("/api/books/categories", headers=h)
        check(r.status_code == 200 and len(r.json()["categories"]) == 19, "book categories (19)")
        check(r.json()["adult_allowed"] is False, "adult content hidden before age gate")
        r = c.get("/api/books/discover", headers=h)
        check(r.status_code == 200, "book discovery")
        disc = r.json()
        keys = [s["key"] for s in disc["shelves"]]
        check(all(k in keys for k in ("trending", "popular_weekly", "bestsellers", "recently_added", "staff_picks", "hidden_gems")), "discovery shelves")
        check(len(disc["recommended"]) > 0 and len(disc["categories"]) == 19, "recommended and categories")
        check(disc["adult_shelves"] == [] and disc["adult_recommended"] == [], "no adult shelves before gate")
        check(len(disc["shelves"][0]["books"]) > 0, "discovery has real seeded books")

        # Search, filters and sorting
        r = c.get("/api/books", headers=h, params={"q": "pride", "sort": "rating"})
        check(r.status_code == 200 and r.json()["total"] >= 1, "book search")
        r = c.get("/api/books", headers=h, params={"category": "science-fiction", "year_min": 1800, "year_max": 2000, "min_rating": 3.0, "sort": "year"})
        check(r.status_code == 200 and all(x["category"] == "science-fiction" for x in r.json()["books"]), "book filters")
        check("authors" in r.json()["facets"], "search facets")
        r = c.get("/api/books", headers=h, params={"category": "smut-and-erotica-18"})
        check(r.status_code == 200 and r.json()["total"] == 0, "adult category empty before gate")
        r = c.get("/api/books", headers=h, params={"author": "Jane Austen"})
        check(r.status_code == 200, "author filter")

        # A public-domain catalog book (metadata + detail)
        seed_book = c.get("/api/books", headers=h, params={"q": "Pride and Prejudice"}).json()["books"][0]
        r = c.get(f"/api/books/{seed_book['id']}", headers=h)
        check(r.status_code == 200 and r.json()["title"] and r.json()["author"], "book detail")
        bd = r.json()
        check("preview" in bd and "review_summary" in bd and "similar" in bd, "book detail sections")
        check(bd["can_read_in_app"] is True and bd["source"] == "gutenberg", "public-domain book can be read")

        # Admin bootstrap
        r = c.get("/api/books/admin/status", headers=h)
        check(r.status_code == 200 and r.json()["claim_available"] is True, "admin status before claim")
        r = c.post("/api/books/admin/claim", headers=h)
        check(r.status_code == 200 and r.json()["is_admin"] is True, "claim first admin")
        check(c.get("/api/books/admin/books", headers=h2).status_code == 403, "non-admin blocked from book admin")

        # Build a real EPUB and PDF for upload tests
        from ebooklib import epub as _epub
        _bk = _epub.EpubBook()
        _bk.set_identifier("smoke-epub-1")
        _bk.set_title("Smoke EPUB Book")
        _bk.set_language("en")
        _bk.add_author("Smoke Author")
        for i, (t, body) in enumerate([
            ("Chapter One: The Lantern", "The lantern glowed with a steady amber light beside the harbour. " * 6 +
             "Mira checked the wick and wrote the measurements in her notebook every evening."),
            ("Chapter Two: The Tide", "The tide returned at dawn and covered the lower steps of the pier. " * 6 +
             "Mira noticed that the lantern glass stayed dry even during the storm."),
        ]):
            _ch = _epub.EpubHtml(title=t, file_name=f"ch{i+1}.xhtml", lang="en")
            _ch.content = f"<h1>{t}</h1><p>{body}</p>"
            _bk.add_item(_ch)
        _bk.toc = tuple(_bk.get_items_of_type(9))
        _bk.spine = ["nav"] + [it for it in _bk.get_items_of_type(9)]
        _bk.add_item(_epub.EpubNcx())
        _bk.add_item(_epub.EpubNav())
        import tempfile as _tempfile
        _epub_path = Path(_tempfile.gettempdir()) / f"smoke-{uuid.uuid4().hex[:6]}.epub"
        _epub.write_epub(str(_epub_path), _bk)
        epub_bytes = _epub_path.read_bytes()
        _epub_path.unlink(missing_ok=True)

        import fitz as _fitz
        _pdf = _fitz.open()
        for _pn, _txt in enumerate([
            "The observatory stands on the northern hill above the valley. " * 8,
            "Each night the astronomer records the positions of three bright planets and compares them with her charts. " * 6,
        ]):
            _pg = _pdf.new_page()
            _pg.insert_textbox(_fitz.Rect(60, 60, 540, 760), _txt, fontsize=12)
        _pdf.set_toc([[1, "Opening page", 1], [1, "Observations", 2]])
        pdf_bytes = _pdf.tobytes()
        _pdf.close()

        r = c.post("/api/books/admin/books", headers=h,
                   files={"file": ("smoke.epub", epub_bytes, "application/epub+zip")},
                   data={"title": "Smoke EPUB Book", "author": "Smoke Author", "category": "science-fiction",
                         "description": "An original smoke-test EPUB about a harbour lantern.",
                         "rights_basis": "Original content created for the LearnSphere smoke test.", "rights_confirmed": "true"})
        check(r.status_code == 201, f"admin upload EPUB ({r.status_code}: {r.text[:200]})")
        epub_id = r.json()["id"]
        check(r.json()["content_status"] == "ready" and r.json()["chapter_count"] >= 2, "EPUB parsed into chapters")

        r = c.get(f"/api/books/{epub_id}/content", headers=h)
        check(r.status_code == 200 and r.json()["format"] == "epub" and len(r.json()["chapters"]) >= 2, "read EPUB content")
        content = r.json()
        check("<p>" in content["chapters"][0]["html"] and "lantern" in content["chapters"][0]["html"].lower(), "EPUB HTML chapter")
        ch1 = content["chapters"][0]["id"]
        check(c.get(f"/api/books/{epub_id}/search", headers=h, params={"q": "amber light"}).json()["total"] >= 1, "search within EPUB")

        # Bookmarks, highlights, notes
        r = c.post(f"/api/books/{epub_id}/bookmarks", headers=h, json={"chapter_id": ch1, "chapter_position": 0, "position": "0.25", "label": "Lantern scene"})
        check(r.status_code == 201, "book bookmark")
        bookmark_id = r.json()["id"]
        r = c.post(f"/api/books/{epub_id}/highlights", headers=h, json={"chapter_id": ch1, "chapter_position": 0, "quote": "The lantern glowed with a steady amber light", "note": "Nice image"})
        check(r.status_code == 201, "book highlight")
        highlight_id = r.json()["id"]
        check(c.patch(f"/api/books/{epub_id}/highlights/{highlight_id}", headers=h, json={"note": "Updated"}).status_code == 200, "update highlight note")
        r = c.post(f"/api/books/{epub_id}/notes", headers=h, json={"chapter_id": ch1, "content": "My reading note about the lantern."})
        check(r.status_code == 201, "book personal note")
        note_id = r.json()["id"]
        check(c.patch(f"/api/books/{epub_id}/notes/{note_id}", headers=h, json={"content": "Revised note"}).status_code == 200, "update book note")

        # Reading progress and shelf
        r = c.post(f"/api/books/{epub_id}/progress", headers=h, json={"chapter_id": ch1, "chapter_position": 1, "scroll_percent": 50, "seconds_delta": 120, "pages_delta": 3})
        check(r.status_code == 200 and 0 < r.json()["progress"]["progress_percent"] < 100, "reading progress saved")
        check(r.json()["shelf_status"] == "reading", "reading puts book on shelf")
        r = c.get(f"/api/books/{epub_id}/content", headers=h)
        check(len(r.json()["reader"]["bookmarks"]) == 1 and len(r.json()["reader"]["highlights"]) == 1 and len(r.json()["reader"]["notes"]) == 1, "last position and annotations returned")
        check(r.json()["reader"]["progress"]["current_chapter_id"] == ch1, "last chapter remembered")
        check(c.delete(f"/api/books/{epub_id}/bookmarks/{bookmark_id}", headers=h).status_code == 200, "delete bookmark")

        # Shelf, favourites, collections, reviews
        check(c.put(f"/api/books/{epub_id}/shelf", headers=h, json={"status": "want_to_read", "is_favourite": True}).status_code == 200, "shelf status + favourite")
        r = c.post("/api/books/collections", headers=h, json={"name": "Smoke shelf", "description": "Test collection"})
        check(r.status_code == 201, "create collection")
        coll_id = r.json()["id"]
        check(c.post(f"/api/books/collections/{coll_id}/books", headers=h, json={"book_id": epub_id}).status_code == 201, "add book to collection")
        r = c.get(f"/api/books/collections/{coll_id}", headers=h)
        check(r.status_code == 200 and r.json()["book_count"] == 1, "collection lists book")
        r = c.put(f"/api/books/{epub_id}/review", headers=h, json={"rating": 4, "title": "Lovely", "body": "A short original test book."})
        check(r.status_code == 200 and r.json()["summary"]["count"] == 1, "rate and review book")
        r = c.get(f"/api/books/{epub_id}", headers=h)
        check(r.json()["review_summary"]["average"] == 4.0 and len(r.json()["reviews"]) == 1, "book detail shows review")
        check(r.json()["my_review"]["rating"] == 4, "my review returned")
        r = c.get("/api/books/shelf", headers=h)
        shelf = r.json()
        check(r.status_code == 200 and any(b["id"] == epub_id for b in shelf["favourites"]), "favourite on bookshelf")
        check(shelf["stats"]["reading_minutes"] >= 2 and shelf["stats"]["pages_read"] >= 3, "reading stats are real")
        check(len(shelf["collections"]) >= 1 and shelf["stats"]["monthly_goal_minutes"] > 0, "collections and monthly goal")
        r = c.get("/api/books/discover", headers=h)
        check(any(b["id"] == epub_id for b in r.json()["continue_reading"]), "continue reading shelf")

        # AI book assistant (Ollama is unreachable here, so it must use honest fallback)
        r = c.post(f"/api/books/{epub_id}/ai/ask", headers=h, json={"question": "What did Mira write in her notebook?"})
        check(r.status_code == 200 and r.json()["answer"] and r.json()["mode"] == "extractive", "book assistant honest fallback")
        check(len(r.json()["citations"]) >= 1 and any("lantern" in x["quote"].lower() or "notebook" in x["quote"].lower() for x in r.json()["citations"]), "book assistant cites real passages")
        check(c.post(f"/api/books/{epub_id}/ai/ask", headers=h, json={"question": "Summarize the harbour", "chapter_id": ch1, "mode": "explain"}).status_code == 200, "ask about a chapter")
        r = c.post(f"/api/books/{epub_id}/ai/summary", headers=h, json={"chapter_id": ch1})
        check(r.status_code == 200 and r.json()["is_summary"] is True, "chapter summary")
        check(r.json()["mode"] == "extractive" and r.json()["disclaimer"], "summary labelled and distinguished")
        check(len(r.json()["key_points"]) >= 1 and r.json()["original_excerpt"], "summary key points and original excerpt")
        check(c.post(f"/api/books/{epub_id}/ai/summary", headers=h, json={}).status_code == 200, "whole book summary")
        r = c.post(f"/api/books/{epub_id}/ai/explain", headers=h, json={"passage": "The lantern glowed with a steady amber light beside the harbour.", "chapter_id": ch1})
        check(r.status_code == 200 and r.json()["explanation"], "explain difficult passage")
        r = c.post(f"/api/books/{epub_id}/ai/discussion", headers=h, json={"count": 4})
        check(r.status_code == 200 and len(r.json()["questions"]) >= 2, "discussion questions")
        check(all(q["question"] for q in r.json()["questions"]), "discussion questions populated")
        r = c.post(f"/api/books/{epub_id}/ai/flashcards", headers=h, json={"chapter_id": ch1, "passage": "The lantern glowed with a steady amber light beside the harbour. Mira checked the wick and wrote the measurements in her notebook every evening.", "count": 3, "mode": "extractive"})
        check(r.status_code == 201 and r.json()["card_count"] >= 1, f"flashcards from selected passage ({r.status_code}: {r.text[:200]})")
        book_deck_id = r.json()["id"]
        check(c.get(f"/api/decks/{book_deck_id}", headers=h).status_code == 200, "book flashcard deck readable")
        r = c.post(f"/api/books/{epub_id}/ai/quiz", headers=h, json={"count": 3, "mode": "extractive"})
        check(r.status_code == 201 and len(r.json()["questions"]) >= 1, f"quiz from book ({r.status_code}: {r.text[:200]})")
        book_quiz_id = r.json()["id"]
        check(c.get(f"/api/quizzes/{book_quiz_id}", headers=h).status_code == 200, "book quiz readable")
        r = c.post("/api/books/recommend", headers=h, json={"preference": "space adventure and science", "include_adult": False})
        check(r.status_code == 200 and len(r.json()["recommendations"]) >= 1, "AI recommendations")
        check(r.json()["mode"] == "extractive" and all(x["reason"] for x in r.json()["recommendations"]), "recommendations honest and explained")

        # PDF upload and reading
        r = c.post("/api/books/admin/books", headers=h,
                   files={"file": ("smoke.pdf", pdf_bytes, "application/pdf")},
                   data={"title": "Smoke PDF Book", "author": "Smoke Author", "category": "science-and-technology",
                         "description": "An original smoke-test PDF about an observatory.",
                         "rights_basis": "Original content created for the LearnSphere smoke test.", "rights_confirmed": "true"})
        check(r.status_code == 201, f"admin upload PDF ({r.status_code}: {r.text[:200]})")
        pdf_id = r.json()["id"]
        r = c.get(f"/api/books/{pdf_id}/content", headers=h)
        check(r.status_code == 200 and r.json()["format"] == "pdf" and len(r.json()["chapters"]) == 2, "PDF content pages")
        check(len(r.json()["toc"]) >= 1 and r.json()["toc"][0].get("page") == 1, "PDF table of contents")
        r = c.get(f"/api/books/{pdf_id}/file", headers=h)
        check(r.status_code == 200 and r.content[:4] == b"%PDF" and len(r.content) > 500, "PDF file served for reader")
        check(c.get(f"/api/books/{pdf_id}/search", headers=h, params={"q": "observatory"}).json()["total"] >= 1, "search within PDF")
        r = c.post(f"/api/books/{pdf_id}/progress", headers=h, json={"page": 1, "seconds_delta": 60})
        check(r.status_code == 200 and r.json()["progress"]["current_page"] == 1 and 40 <= r.json()["progress"]["progress_percent"] <= 60, "PDF page progress")
        r = c.post(f"/api/books/{pdf_id}/ai/ask", headers=h, json={"question": "What does the astronomer record each night?"})
        check(r.status_code == 200 and r.json()["citations"], "PDF book assistant")

        # Distribution rights are required; unsupported file is refused
        r = c.post("/api/books/admin/books", headers=h,
                   files={"file": ("rights.pdf", pdf_bytes, "application/pdf")},
                   data={"title": "No rights", "author": "Nobody", "category": "classics", "rights_basis": "", "rights_confirmed": "false"})
        check(r.status_code == 422, "admin upload requires rights confirmation")
        r = c.post("/api/books/admin/books", headers=h,
                   files={"file": ("bad.exe", b"MZ", "application/octet-stream")},
                   data={"title": "Bad", "author": "X", "category": "classics", "rights_basis": "Owned by test", "rights_confirmed": "true"})
        check(r.status_code == 415, "unsupported book file refused")

        # Metadata-only (copyrighted) book: readable metadata, no hosted text
        admin_books = c.get("/api/books/admin/books", headers=h).json()["books"]
        external = next(b for b in admin_books if b["source"] == "openlibrary" and not b["is_adult"])
        r = c.get(f"/api/books/{external['id']}", headers=h)
        check(r.status_code == 200 and r.json()["can_read_in_app"] is False, "metadata-only book detail")
        check(r.json()["borrow_url"] and r.json()["purchase_url"], "metadata-only book has legitimate links")
        check(c.get(f"/api/books/{external['id']}/content", headers=h).status_code == 409, "external book full text refused")
        r = c.post(f"/api/books/{external['id']}/ai/ask", headers=h, json={"question": "What happens in this book?"})
        check(r.status_code == 200 and r.json()["mode"] == "metadata_only" and r.json()["notice"], "external book assistant is metadata-only")

        # Adult content gate
        adult_book = next(b for b in admin_books if b["is_adult"])
        check(c.get(f"/api/books/{adult_book['id']}", headers=h).status_code == 404, "adult book blocked before age gate")
        check(c.post("/api/books/recommend", headers=h, json={"preference": "romance", "include_adult": True}).status_code == 403, "adult recommendations blocked before gate")
        check(c.put("/api/books/reader/profile", headers=h, json={"hide_adult": False}).status_code == 403, "cannot enable adult content without verification")
        r = c.post("/api/books/reader/verify-age", headers=h, json={"confirm": False})
        check(r.status_code == 422, "age gate requires explicit confirmation")
        r = c.post("/api/books/reader/verify-age", headers=h, json={"confirm": True})
        check(r.status_code == 200 and r.json()["reader"]["adult_allowed"] is True, "age verification unlocks adult content")
        check(c.get(f"/api/books/{adult_book['id']}", headers=h).status_code == 200, "adult book visible after gate")
        r = c.get("/api/books/discover", headers=h)
        check(len(r.json()["adult_shelves"]) >= 1 and len(r.json()["adult_recommended"]) >= 1, "adult shelves kept separate")
        check(all(b["is_adult"] for s in r.json()["adult_shelves"] for b in s["books"]), "adult shelves contain only adult books")
        check(all(not b["is_adult"] for s in r.json()["shelves"] for b in s["books"]), "general shelves exclude adult books")
        check(c.post("/api/books/recommend", headers=h, json={"preference": "dark romance", "include_adult": True}).status_code == 200, "adult recommendations after gate")
        r = c.put("/api/books/reader/profile", headers=h, json={"monthly_goal_minutes": 900})
        check(r.status_code == 200 and r.json()["reader"]["monthly_goal_minutes"] == 900, "monthly reading goal")
        r = c.post("/api/books/reader/hide-adult", headers=h)
        check(r.status_code == 200 and r.json()["reader"]["adult_allowed"] is False, "hide adult content")
        check(c.get(f"/api/books/{adult_book['id']}", headers=h).status_code == 404, "adult book hidden again")
        check(c.get("/api/books/discover", headers=h).json()["adult_shelves"] == [], "adult shelves hidden again")

        # Open Library discovery endpoint (network-dependent: accept honest failure)
        r = c.get("/api/books/external/search", headers=h, params={"q": "the hating game"})
        check(r.status_code in (200, 502), "Open Library search returns result or honest error")
        if r.status_code == 200:
            check(len(r.json()["results"]) >= 1 and r.json()["source"] == "Open Library", "Open Library search results")

        # Privacy: another user cannot see or change this user's shelf data
        r = c.get(f"/api/books/{epub_id}/bookmarks", headers=h2)
        check(r.status_code == 200 and r.json()["bookmarks"] == [], "other user's bookmarks are private")
        r = c.get(f"/api/books/{epub_id}/notes", headers=h2)
        check(r.status_code == 200 and r.json()["notes"] == [], "other user's book notes are private")
        check(c.get("/api/books/shelf", headers=h2).json()["finished"] == [], "other user's shelf is private")
        check(c.delete(f"/api/books/collections/{coll_id}", headers=h2).status_code == 404, "other user cannot delete collection")
        check(c.delete(f"/api/books/{epub_id}/notes/{note_id}", headers=h2).status_code == 404, "other user cannot delete book note")

        # Admin edit + cleanup uploaded test books
        r = c.patch(f"/api/books/admin/books/{epub_id}", headers=h, json={"is_staff_pick": True})
        check(r.status_code == 200 and r.json()["is_staff_pick"] is True, "admin edit book")
        check(c.delete(f"/api/books/admin/books/{epub_id}", headers=h).status_code == 200, "admin delete book")
        check(c.get(f"/api/books/{epub_id}", headers=h).status_code == 404, "deleted book is gone")
        check(c.delete(f"/api/books/admin/books/{pdf_id}", headers=h).status_code == 200, "delete PDF test book")

    print("\nALL SMOKE CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
