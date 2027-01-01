"""LearnSphere FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import BASE_DIR, settings
from .database import Base, SessionLocal, engine, is_postgres
from .routers import (
    auth, book_admin, books, courses, discover, documents, exports, flashcards, groups, progress, quizzes, stats,
    system, tutor, users,
)
from .services.books import backfill_subcategories, seed_books
from .services.rate_limit import check_rate_limit
from .services.seed import seed_curated

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("learnsphere")

FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"


def ensure_book_columns() -> None:
    """Add new Book columns to an existing database (no migration system yet)."""
    try:
        if is_postgres():
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE books ADD COLUMN IF NOT EXISTS subcategory VARCHAR(80)"))
        else:
            with engine.begin() as conn:
                cols = {row[1] for row in conn.execute(text("PRAGMA table_info(books)")).all()}
                if cols and "subcategory" not in cols:
                    conn.execute(text("ALTER TABLE books ADD COLUMN subcategory VARCHAR(80)"))
    except Exception:
        logger.exception("Could not ensure the books.subcategory column")


DEFAULT_SECRET = "learnsphere-local-development-secret-change-me"


def validate_production_settings() -> None:
    """Refuse to start production with unsafe defaults. Local development is unchanged."""
    if not settings.is_production:
        return
    problems: list[str] = []
    if settings.secret_key == DEFAULT_SECRET or len(settings.secret_key or "") < 32:
        problems.append("SECRET_KEY must be a long random value (at least 32 characters).")
    if settings.debug:
        problems.append("DEBUG must be false.")
    if settings.expose_reset_token:
        problems.append("EXPOSE_RESET_TOKEN must be false.")
    if not settings.cors_origin_list or "*" in settings.cors_origin_list:
        problems.append("CORS_ORIGINS must list your exact web origin(s), not a wildcard.")
    if problems:
        raise RuntimeError("Unsafe production configuration: " + " ".join(problems))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_production_settings()
    if is_postgres():
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    ensure_book_columns()
    db: Session = SessionLocal()
    try:
        seed_curated(db)
    except Exception:
        logger.exception("Curated course seeding failed (the app will still start)")
    try:
        seed_books(db)
        backfill_subcategories(db)
    except Exception:
        logger.exception("Book catalog seeding failed (the app will still start)")
    finally:
        db.close()
    yield


app = FastAPI(
    title=f"{settings.app_name} API",
    description="LearnSphere API: turn your own materials into AI-guided, cited courses.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/openapi.json",
)


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    limited = check_rate_limit(request, settings)
    if limited is not None:
        response = limited
    else:
        response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
    return response


# CORS is added after the middleware above so it also adds headers to rate-limit responses.
if settings.debug and not settings.is_production:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.rstrip("/") for o in settings.cors_origin_list],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server. Please try again."})


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok", "app": settings.app_name, "environment": settings.environment}


# Book admin routes come before the book routes so /books/admin/* is not read as a book id.
for module in (auth, users, documents, courses, tutor, progress, quizzes, flashcards, discover, groups, exports, system,
               stats, book_admin, books):
    app.include_router(module.router, prefix="/api")


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def api_not_found(rest: str):
    raise HTTPException(status_code=404, detail=f"API route not found: /api/{rest}")


if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path in ("api", "docs", "openapi.json"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND_DIST.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Frontend build not found")
