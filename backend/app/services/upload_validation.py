"""Basic content checks for uploaded files (defence in depth beyond the file extension)."""
from __future__ import annotations

import io
import zipfile

IMAGE_SIGNATURES = {
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "gif": [b"GIF87a", b"GIF89a"],
}


def _is_zip(data: bytes) -> bool:
    return data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def is_valid_epub(data: bytes) -> bool:
    if not _is_zip(data):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            return "META-INF/container.xml" in names and "mimetype" in names
    except Exception:
        return False


def is_valid_docx(data: bytes) -> bool:
    if not _is_zip(data):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return "word/document.xml" in set(zf.namelist())
    except Exception:
        return False


def is_valid_pdf(data: bytes) -> bool:
    return data[:5] == b"%PDF-"


def is_valid_text(data: bytes) -> bool:
    if b"\x00" in data[:4096]:
        return False
    try:
        data[:8192].decode("utf-8")
        return True
    except UnicodeDecodeError:
        # Allow legacy encodings only if the sample is mostly printable text.
        printable = sum(1 for b in data[:2048] if 32 <= b < 127 or b in (9, 10, 13))
        return len(data[:2048]) > 0 and printable / min(len(data), 2048) > 0.85


def document_content_ok(ext: str, data: bytes) -> bool:
    """Check that uploaded study material matches its extension."""
    ext = (ext or "").lower().lstrip(".")
    if ext == "pdf":
        return is_valid_pdf(data)
    if ext == "epub":
        return is_valid_epub(data)
    if ext == "docx":
        return is_valid_docx(data)
    if ext in ("txt", "md"):
        return is_valid_text(data)
    return False


def book_content_ok(ext: str, data: bytes) -> bool:
    """Check that an uploaded EPUB/PDF/TXT book matches its extension."""
    ext = (ext or "").lower().lstrip(".")
    if ext == "pdf":
        return is_valid_pdf(data)
    if ext == "epub":
        return is_valid_epub(data)
    if ext == "txt":
        return is_valid_text(data)
    return False


def image_content_ok(data: bytes) -> bool:
    """Accept JPEG, PNG, GIF and WebP cover images (SVG is refused on purpose)."""
    if any(data.startswith(sig) for sigs in IMAGE_SIGNATURES.values() for sig in sigs):
        return True
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
