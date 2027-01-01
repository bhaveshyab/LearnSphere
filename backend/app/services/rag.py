import hashlib
import math
import re
from collections import Counter

import httpx
from sqlalchemy import select

from ..config import settings
from ..database import is_postgres
from ..models import DocumentChunk

WORD_RE = re.compile(r"[\w\u00C0-\u024F\u0900-\u097F\u0C80-\u0CFF]+", re.UNICODE)
STOPWORDS = set("""a an the and or but if then than so of to in on at by for with from as is are was were be been being
this that these those it its their there here we you your they he she his her not no do does did done can could should would
will may might must have has had about into over under between within across during before after above below up down out off
also such very more most other another each some any all both few many much own same what when where why how which who
please explain tell me about""".split())
DIM = 384


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in WORD_RE.findall(text or "") if len(w) >= 2]


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and not t.isdigit()]


def local_embedding(text: str, dim: int = DIM) -> list[float]:
    vec = [0.0] * dim
    tokens = content_tokens(text)
    for tok in tokens:
        idx = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "big") % dim
        vec[idx] += 1.0
        if len(tok) >= 6:
            for i in range(len(tok) - 3):
                gram = "#" + tok[i:i + 4]
                gi = int.from_bytes(hashlib.blake2b(gram.encode("utf-8"), digest_size=4).digest(), "big") % dim
                vec[gi] += 0.25
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [round(v / norm, 6) for v in vec]


async def embed_texts(texts: list[str]) -> tuple[list[list[float]], str]:
    """Return embeddings and the provider name. 384 dimensions are required for pgvector."""
    if settings.ollama_embed_model:
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                                      json={"model": settings.ollama_embed_model, "input": texts})
                r.raise_for_status()
                data = r.json().get("embeddings") or []
                if len(data) == len(texts) and all(len(v) == DIM for v in data):
                    return data, f"ollama:{settings.ollama_embed_model}"
        except Exception:
            pass
    return [local_embedding(t) for t in texts], "local-hash-384"


def cosine(a, b) -> float:
    if a is None or b is None:
        return 0.0
    try:
        av = [float(x) for x in a]
        bv = [float(x) for x in b]
    except Exception:
        return 0.0
    if len(av) != len(bv) or not av:
        return 0.0
    dot = sum(x * y for x, y in zip(av, bv))
    na = math.sqrt(sum(x * x for x in av))
    nb = math.sqrt(sum(y * y for y in bv))
    return dot / (na * nb) if na and nb else 0.0


def lexical_score(query: str, content: str) -> float:
    q = content_tokens(query)
    if not q:
        return 0.0
    c = Counter(content_tokens(content))
    total = 0.0
    for term in set(q):
        total += (1.0 + math.log(c[term])) if c.get(term) else 0.0
    return total / len(set(q))


def retrieve_chunks(db, user_id: str, query: str, document_ids: list[str] | None = None,
                    course_id: str | None = None, limit: int = 6, min_score: float = 0.06) -> list[dict]:
    """Hybrid semantic + lexical retrieval over the user's own chunks."""
    if course_id:
        from ..models import Course  # local import avoids a cycle
        course = db.get(Course, course_id)
        if not course or course.user_id != user_id:
            return []
        # Courses can be built from several documents. The caller passes every source
        # document id; the primary document is always included.
        related_docs = {course.document_id} if course.document_id else set()
        if document_ids:
            related_docs.update(document_ids)
        if not related_docs:
            return []
        stmt = select(DocumentChunk).where(
            DocumentChunk.user_id == user_id, DocumentChunk.document_id.in_(list(related_docs)))
    else:
        stmt = select(DocumentChunk).where(DocumentChunk.user_id == user_id)
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
    if is_postgres():
        qvec = local_embedding(query)
        try:
            rows = db.scalars(stmt.order_by(DocumentChunk.embedding.cosine_distance(qvec)).limit(max(limit * 8, 40))).all()
        except Exception:
            db.rollback()
            rows = db.scalars(stmt.order_by(DocumentChunk.chunk_index).limit(4000)).all()
    else:
        rows = db.scalars(stmt.order_by(DocumentChunk.document_id, DocumentChunk.chunk_index).limit(4000)).all()
    qvec = local_embedding(query)
    query_terms = content_tokens(query)
    scored: list[dict] = []
    for ch in rows:
        sem = max(0.0, cosine(qvec, ch.embedding)) if ch.embedding is not None else 0.0
        lex = lexical_score(query, ch.content)
        lex_norm = min(1.0, lex / 2.0)
        score = 0.62 * sem + 0.38 * lex_norm
        # Small exact-phrase boost.
        if len(query_terms) >= 2 and " ".join(query_terms) in " ".join(tokenize(ch.content)):
            score += 0.08
        if score >= min_score:
            scored.append({"chunk": ch, "score": round(score, 4)})
    scored.sort(key=lambda r: -r["score"])
    return scored[:limit]


def format_source_blocks(hits: list[dict], start: int = 1) -> str:
    blocks = []
    for i, hit in enumerate(hits, start):
        ch = hit["chunk"] if isinstance(hit, dict) else hit
        label = getattr(ch, "label", "") or "Source"
        content = re.sub(r"\s+", " ", getattr(ch, "content", "") or "")
        blocks.append(f"[S{i}] {label}\n{content[:2200]}")
    return "\n\n".join(blocks)
