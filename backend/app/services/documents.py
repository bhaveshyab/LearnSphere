"""Document ingestion: PDF, EPUB, DOCX, text, web articles and YouTube transcripts."""
import asyncio
import ipaddress
import logging
import re
import socket
from io import BytesIO
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import delete

from ..database import SessionLocal
from ..models import Document, DocumentChunk, DocumentSource
from .rag import embed_texts
from .storage import load_bytes

logger = logging.getLogger("learnsphere.documents")

MAX_CHARS = 1100
OVERLAP_CHARS = 140
USER_AGENT = "Mozilla/5.0 (compatible; LearnSphere/1.0; educational RAG reader)"


class ExtractionError(RuntimeError):
    pass


def clean_text(text: str) -> str:
    text = text or ""
    text = text.replace("\x00", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _sentence_pieces(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts = re.split(r"(?<=[.!?।])\s+|\n+", text)
    pieces: list[str] = []
    current = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if len(p) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            buf = ""
            for word in p.split():
                if len(buf) + len(word) + 1 > max_chars:
                    pieces.append(buf)
                    buf = word
                else:
                    buf = (buf + " " + word).strip()
            if buf:
                pieces.append(buf)
            continue
        if current and len(current) + 1 + len(p) > max_chars:
            pieces.append(current)
            current = p
        else:
            current = (current + " " + p).strip()
    if current:
        pieces.append(current)
    return pieces


def chunk_units(units: list[dict], max_chars: int = MAX_CHARS, overlap: int = OVERLAP_CHARS) -> list[dict]:
    chunks: list[dict] = []
    for unit in units:
        text = clean_text(unit.get("text", ""))
        if len(text) < 2:
            continue
        pieces = _sentence_pieces(text, max_chars)
        prev_tail = ""
        for i, piece in enumerate(pieces):
            content = (prev_tail + "\n" + piece).strip() if prev_tail and i > 0 else piece
            chunks.append({
                "content": content,
                "locator": unit.get("locator") or {},
                "label": unit.get("label") or "Source",
                "page_number": unit.get("page_number"),
                "section": unit.get("section"),
            })
            words = piece.split()
            tail_words: list[str] = []
            count = 0
            for w in reversed(words):
                if count + len(w) + 1 > overlap:
                    break
                tail_words.insert(0, w)
                count += len(w) + 1
            prev_tail = " ".join(tail_words)
    return chunks


def _markdown_units(text: str) -> list[dict]:
    text = clean_text(text)
    lines = text.split("\n")
    heading_re = re.compile(r"^(#{1,6})\s+(.+)$")
    units: list[dict] = []
    heading = "Opening"
    buf: list[str] = []

    def flush():
        nonlocal buf
        body = "\n".join(buf).strip()
        if body:
            units.append({"text": body, "locator": {"section": heading}, "section": heading,
                          "label": f"Section: {heading}"[:280]})
        buf = []

    for line in lines:
        m = heading_re.match(line.strip())
        if m:
            flush()
            heading = m.group(2).strip()[:120]
        else:
            buf.append(line)
    flush()
    if not units and text:
        units.append({"text": text, "locator": {"section": "Document"}, "section": "Document", "label": "Document"})
    return units


def extract_txt(data: bytes) -> dict:
    text = data.decode("utf-8", errors="replace")
    return {"units": _markdown_units(text), "page_count": 0}


def extract_pdf(data: bytes) -> dict:
    import fitz  # PyMuPDF
    doc = fitz.open(stream=data, filetype="pdf")
    units = []
    for i, page in enumerate(doc):
        text = clean_text(page.get_text("text"))
        if len(text) < 2:
            continue
        units.append({"text": text, "locator": {"page": i + 1}, "page_number": i + 1, "label": f"Page {i + 1}"})
    page_count = doc.page_count
    doc.close()
    if not units:
        raise ExtractionError("No selectable text was found in this PDF. Scanned PDFs need OCR first.")
    return {"units": units, "page_count": page_count}


def extract_docx(data: bytes) -> dict:
    from docx import Document as DocxDocument
    doc = DocxDocument(BytesIO(data))
    units = []
    heading = "Opening"
    body: list[str] = []
    para_no = 0

    def flush():
        nonlocal body
        text = "\n".join(body).strip()
        if text:
            units.append({"text": text, "locator": {"heading": heading, "paragraph": para_no},
                          "section": heading, "label": f"{heading} · paragraph {para_no}"[:280]})
        body = []

    for para in doc.paragraphs:
        text = clean_text(para.text)
        if not text:
            continue
        style = (para.style.name if para.style is not None else "") or ""
        if style.lower().startswith("heading") or style.lower() == "title":
            flush()
            heading = text[:120]
            para_no = 0
        else:
            para_no += 1
            body.append(text)
    flush()
    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = [clean_text(c.text) for c in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            units.append({"text": "\n".join(rows), "locator": {"heading": "Table"}, "section": "Table", "label": "Table"})
    if not units:
        raise ExtractionError("No readable paragraphs were found in this DOCX file.")
    return {"units": units, "page_count": len(units)}


def extract_epub(data: bytes) -> dict:
    from ebooklib import ITEM_DOCUMENT, epub
    book = epub.read_epub(BytesIO(data))
    toc_titles: dict[str, str] = {}
    try:
        def walk(items):
            for it in items:
                if isinstance(it, tuple):
                    section, children = it[0], it[1]
                    href = getattr(section, "href", "") or ""
                    toc_titles[href.split("#")[0]] = getattr(section, "title", "") or ""
                    walk(children)
                else:
                    href = getattr(it, "href", "") or ""
                    toc_titles[href.split("#")[0]] = getattr(it, "title", "") or ""
        walk(book.toc)
    except Exception:
        pass
    units = []
    chapter_no = 0
    for item in book.get_items_of_type(ITEM_DOCUMENT):
        soup = BeautifulSoup(item.get_content(), "html.parser")
        for tag in soup(["script", "style", "nav"]):
            tag.decompose()
        text = clean_text(soup.get_text("\n"))
        if len(text) < 20:
            continue
        chapter_no += 1
        name = toc_titles.get(item.get_file_name(), "") or ""
        if not name:
            h = soup.find(["h1", "h2", "h3"])
            name = h.get_text(" ", strip=True) if h else f"Chapter {chapter_no}"
        sections: list[tuple[str, list[str]]] = []
        cur_title = name
        cur_body: list[str] = []
        for el in soup.find_all(["h1", "h2", "h3", "p", "li", "blockquote"]):
            if el.name in ("h1", "h2", "h3"):
                if cur_body:
                    sections.append((cur_title, cur_body))
                    cur_body = []
                cur_title = f"{name} · {el.get_text(' ', strip=True)}"[:180]
            else:
                t = clean_text(el.get_text(" ", strip=True))
                if t:
                    cur_body.append(t)
        if cur_body:
            sections.append((cur_title, cur_body))
        if not sections:
            sections = [(name, [text])]
        for sec_title, sec_body in sections:
            units.append({
                "text": "\n".join(sec_body),
                "locator": {"chapter": chapter_no, "chapter_title": name, "section": sec_title},
                "section": sec_title,
                "label": f"Chapter {chapter_no} · {sec_title}"[:280],
            })
    if not units:
        raise ExtractionError("No readable chapters were found in this EPUB file.")
    return {"units": units, "page_count": chapter_no}


def validate_public_url(url: str) -> None:
    """Block loopback, private-network and link-local targets (SSRF protection)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ExtractionError("Only public http(s) URLs are supported.")
    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "metadata.google.internal") or host.endswith(".local") or host.endswith(".internal"):
        raise ExtractionError("Only public web addresses are allowed.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ExtractionError("This web address could not be resolved.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        mapped = getattr(ip, "ipv4_mapped", None)
        targets = [ip] + ([mapped] if mapped else [])
        for addr in targets:
            if (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved
                    or addr.is_unspecified):
                raise ExtractionError("Only public web addresses are allowed.")


def extract_web(url: str) -> dict:
    parsed = urlparse(url)
    validate_public_url(url)
    try:
        r = httpx.get(url, follow_redirects=True, timeout=25, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        # A public URL may redirect to a private address; check the final destination too.
        validate_public_url(str(r.url))
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"Could not fetch this URL: {type(exc).__name__}. The site may block readers.") from exc
    ctype = r.headers.get("content-type", "")
    if "html" not in ctype and "text" not in ctype:
        raise ExtractionError("This URL did not return an HTML article.")
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"]):
        tag.decompose()
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"].strip()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    units = []
    section = title or parsed.netloc
    buf: list[str] = []

    def flush():
        nonlocal buf
        body = "\n".join(buf).strip()
        if len(body) >= 40:
            loc = {"url": url, "section": section}
            units.append({"text": body, "locator": loc, "section": section, "label": f"{section} · {parsed.netloc}"[:280]})
        buf = []

    for el in root.find_all(["h2", "h3", "p", "li", "blockquote"]):
        t = clean_text(el.get_text(" ", strip=True))
        if not t:
            continue
        if el.name in ("h2", "h3"):
            flush()
            section = t[:140]
        elif len(t) >= 30:
            buf.append(t)
    flush()
    if not units:
        raise ExtractionError("No article text could be extracted from this URL.")
    return {"units": units, "page_count": len(units), "title": title or parsed.netloc}


def _yt_format(seconds: float) -> str:
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def extract_youtube(url: str) -> dict:
    from urllib.parse import parse_qs
    from youtube_transcript_api import YouTubeTranscriptApi, NoTranscriptFound, TranscriptsDisabled
    parsed = urlparse(url)
    vid = ""
    if parsed.netloc in ("youtu.be", "www.youtu.be"):
        vid = parsed.path.strip("/").split("/")[0]
    elif "youtube.com" in parsed.netloc:
        vid = parse_qs(parsed.query).get("v", [""])[0]
        if not vid and "/shorts/" in parsed.path:
            vid = parsed.path.split("/shorts/")[1].split("/")[0]
        if not vid and "/embed/" in parsed.path:
            vid = parsed.path.split("/embed/")[1].split("/")[0]
    if not vid:
        raise ExtractionError("This is not a valid YouTube video URL.")
    api = YouTubeTranscriptApi()
    raw = []
    try:
        try:
            fetched = api.fetch(vid, languages=["en", "en-US", "en-GB", "hi", "ta", "de"])
        except Exception:
            tl = api.list(vid)
            transcript = tl.find_transcript(["en", "en-US", "en-GB", "hi", "ta", "de"])
            fetched = transcript.fetch()
        for s in fetched:
            if isinstance(s, dict):
                raw.append((float(s.get("start", 0)), float(s.get("duration", 0)), s.get("text", "")))
            else:
                raw.append((float(s.start), float(s.duration), s.text))
    except (NoTranscriptFound, TranscriptsDisabled) as exc:
        raise ExtractionError("No public transcript is available for this video.") from exc
    except Exception as exc:
        raise ExtractionError(
            f"Could not retrieve the YouTube transcript: {type(exc).__name__}. YouTube may block transcript access from this network."
        ) from exc
    if not raw:
        raise ExtractionError("The YouTube transcript is empty.")
    units = []
    buf, start, end = [], 0.0, 0.0
    for s_start, dur, text in raw:
        text = clean_text(text)
        if not text:
            continue
        if not buf:
            start = s_start
        buf.append(text)
        end = s_start + dur
        if sum(len(x) for x in buf) >= 850:
            label = f"{_yt_format(start)}–{_yt_format(end)}"
            units.append({"text": " ".join(buf), "locator": {"video_id": vid, "start": round(start, 2), "end": round(end, 2),
                                                              "url": f"https://www.youtube.com/watch?v={vid}&t={int(start)}s"},
                          "section": label, "label": label})
            buf = []
    if buf:
        label = f"{_yt_format(start)}–{_yt_format(end)}"
        units.append({"text": " ".join(buf), "locator": {"video_id": vid, "start": round(start, 2), "end": round(end, 2),
                                                          "url": f"https://www.youtube.com/watch?v={vid}&t={int(start)}s"},
                      "section": label, "label": label})
    return {"units": units, "page_count": len(units)}


def extract_for_document(file_type: str, data: bytes | None, source_url: str | None) -> dict:
    ft = (file_type or "").lower()
    if ft == "pdf":
        return extract_pdf(data)
    if ft == "epub":
        return extract_epub(data)
    if ft == "docx":
        return extract_docx(data)
    if ft in ("txt", "md", "text"):
        return extract_txt(data or b"")
    if ft == "web":
        return extract_web(source_url or "")
    if ft == "youtube":
        return extract_youtube(source_url or "")
    raise ExtractionError(f"Unsupported file type: {ft}")


async def process_document_job(document_id: str) -> None:
    db = SessionLocal()
    doc = db.get(Document, document_id)
    if not doc:
        db.close()
        return
    try:
        doc.status = "processing"
        doc.progress = 12
        doc.error = None
        db.commit()

        data = None
        if doc.file_type not in ("web", "youtube"):
            data = await asyncio.to_thread(load_bytes, doc.storage_path or "")
        extracted = await asyncio.to_thread(extract_for_document, doc.file_type, data, doc.source_url)
        chunks = chunk_units(extracted.get("units") or [])
        if not chunks:
            raise ExtractionError("No readable text was found in this material.")
        doc.progress = 55
        db.commit()

        texts = [c["content"] for c in chunks]
        vectors, _provider = await embed_texts(texts)

        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
        db.execute(delete(DocumentSource).where(DocumentSource.document_id == doc.id))
        db.flush()
        for i, c in enumerate(chunks):
            db.add(DocumentChunk(
                document_id=doc.id, user_id=doc.user_id, chunk_index=i, content=c["content"],
                locator=c["locator"], label=c["label"][:300], page_number=c.get("page_number"),
                section=c.get("section"), token_count=len(c["content"].split()),
                embedding=vectors[i] if i < len(vectors) else None,
            ))
        full_text = "\n\n".join(c["content"] for c in chunks)
        doc.extracted_text = full_text[:2_000_000]
        doc.char_count = len(full_text)
        doc.page_count = int(extracted.get("page_count") or 0)
        doc.chunk_count = len(chunks)
        if extracted.get("title") and (not doc.title or doc.title == doc.original_name or doc.title == "Untitled material"):
            doc.title = extracted["title"][:300]
        db.add(DocumentSource(
            document_id=doc.id, user_id=doc.user_id, source_type=doc.file_type, source_url=doc.source_url,
            locator={"chunk_count": len(chunks), "page_count": doc.page_count}, label=doc.title,
        ))
        doc.status = "ready"
        doc.progress = 100
        db.commit()
    except Exception as exc:
        logger.exception("Document processing failed for %s", document_id)
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = "failed"
            doc.progress = 100
            doc.error = str(exc)[:2000]
            db.commit()
    finally:
        db.close()
