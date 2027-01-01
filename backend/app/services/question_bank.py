"""Grounded local question and flashcard builders.

These functions never call an LLM. They make deterministic questions from source
sentences and keep the exact supporting quote. The UI labels this output as
"extractive", not AI-generated.
"""
import math
import random
import re
from collections import Counter

STOPWORDS = set("""a an the and or but if then than so of to in on at by for with from as is are was were be been being
this that these those it its their there here we you your they he she his her not no do does did done can could should would
will may might must have has had about into over under between within across during before after above below up down out off
also such very more most other another each some any all both few many much own same can't don't doesn't isn't aren't
which who whom whose what when where why how while because although though through per via etc""".split())
WORD_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u0900-\u097F\u0C80-\u0CFF][A-Za-z0-9\u00C0-\u024F\u0900-\u097F\u0C80-\u0CFF'\-]*")


def clip(text: str, n: int = 420) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def sentences(text: str) -> list[str]:
    text = re.sub(r"\r", "\n", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    raw = re.split(r"(?<=[.!?])\s+|\n+", text)
    out: list[str] = []
    for s in raw:
        s = s.strip(" \t-•*–—")
        s = re.sub(r"^\d+[.)]\s+", "", s)
        if len(s) < 35 or len(s) > 340:
            continue
        if s.count("http") > 0:
            continue
        if not re.search(r"[.!?]$", s):
            s = s.rstrip(",;:") + "."
        out.append(s)
    return out


def terms_in(text: str) -> list[str]:
    words = WORD_RE.findall(text or "")
    seen: dict[str, str] = {}
    for w in words:
        key = w.lower().strip("'-")
        if len(key) < 4 or key in STOPWORDS or key.isdigit():
            continue
        if key not in seen:
            seen[key] = w.strip("'-")
    # Prefer longer, more specific terms first for the answer slot.
    return sorted(seen.values(), key=lambda w: (-len(w), w.lower()))


def top_terms(text: str, n: int = 8) -> list[str]:
    words = WORD_RE.findall(text or "")
    counts: Counter[str] = Counter()
    display: dict[str, str] = {}
    for w in words:
        key = w.lower().strip("'-")
        if len(key) < 4 or key in STOPWORDS or key.isdigit():
            continue
        counts[key] += 1
        display.setdefault(key, w.strip("'-"))
    return [display[k] for k, _ in counts.most_common(n)]


def _term_pool(chunks: list) -> list[str]:
    text = "\n".join(getattr(c, "content", "") or "" for c in chunks)
    return top_terms(text, 60)


def _find_term(sentence: str, pool: list[str]) -> str | None:
    lowered = sentence.lower()
    for term in pool:
        if len(term) < 4:
            continue
        if re.search(r"\b" + re.escape(term.lower()) + r"\b", lowered):
            return term
    local = terms_in(sentence)
    return local[0] if local else None


def _blank(sentence: str, term: str) -> str:
    return re.sub(r"\b" + re.escape(term) + r"\b", "_____", sentence, count=1, flags=re.IGNORECASE)


def _source(chunk) -> dict:
    return {
        "chunk_id": getattr(chunk, "id", None),
        "document_id": getattr(chunk, "document_id", None),
        "label": getattr(chunk, "label", "") or "Source",
        "quote": clip(getattr(chunk, "content", ""), 420),
    }


def _sentence_quote(sentence: str) -> str:
    return clip(sentence, 420)


def _candidates(chunks: list) -> list[tuple[object, str]]:
    seen = set()
    result = []
    for chunk in chunks:
        for s in sentences(getattr(chunk, "content", "") or ""):
            key = s.lower()[:80]
            if key in seen:
                continue
            seen.add(key)
            result.append((chunk, s))
    return result


def make_questions(chunks: list, count: int = 5, types: list[str] | None = None, seed: int = 7) -> list[dict]:
    allowed = types or ["mcq", "true_false", "fill_blank", "short_answer"]
    rng = random.Random(seed)
    pool = _term_pool(chunks)
    cands = _candidates(chunks)
    rng.shuffle(cands)
    if not cands:
        return []
    questions: list[dict] = []
    used_prompts: set[str] = set()
    used_sentences: set[str] = set()
    type_cycle = allowed[:]
    # Keep the requested type mix balanced.
    queue: list[str] = []
    while len(queue) < count * 2:
        queue.extend(type_cycle)
    q_index = 0
    pass_no = 0
    while len(questions) < count and pass_no < 4:
        pass_no += 1
        for chunk, sentence in cands:
            if len(questions) >= count:
                break
            if sentence in used_sentences and len(cands) > count:
                continue
            term = _find_term(sentence, pool)
            if not term:
                continue
            qtype = queue[q_index % len(queue)]
            q_index += 1
            src = _source(chunk)
            quote = _sentence_quote(sentence)
            base = {
                "type": qtype,
                "concept": term,
                "source_chunk_id": src["chunk_id"],
                "source_label": src["label"],
                "source_quote": quote,
                "source_document_id": src["document_id"],
            }
            item = None
            if qtype == "mcq":
                distractors = [t for t in pool if t.lower() != term.lower() and abs(len(t) - len(term)) <= 8][:12]
                if len(distractors) < 3:
                    distractors = [t for t in pool if t.lower() != term.lower()][:12]
                if len(distractors) >= 3:
                    picks = rng.sample(distractors, 3) + [term]
                    rng.shuffle(picks)
                    item = {
                        **base,
                        "prompt": f"Complete the statement from the source: “{_blank(sentence, term)}”",
                        "options": picks,
                        "answer": {"answer_index": picks.index(term), "answer": term},
                        "explanation": f"The source says: “{sentence}”",
                    }
            elif qtype == "true_false":
                make_true = (q_index % 2 == 0)
                other_terms = [t for t in pool if t.lower() != term.lower() and len(t) >= 4]
                if make_true or not other_terms:
                    prompt = f"True or false — the source states: “{sentence}”"
                    item = {**base, "prompt": prompt, "options": ["True", "False"], "answer": {"answer": True},
                            "explanation": f"This statement appears in the source: “{sentence}”"}
                else:
                    other = rng.choice(other_terms[:15])
                    changed = re.sub(r"\b" + re.escape(term) + r"\b", other, sentence, count=1, flags=re.IGNORECASE)
                    item = {**base, "prompt": f"True or false — the source states: “{changed}”", "options": ["True", "False"],
                            "answer": {"answer": False},
                            "explanation": f"False. The source says “{term}”, not “{other}”: “{sentence}”"}
            elif qtype == "fill_blank":
                item = {
                    **base,
                    "prompt": f"Fill in the blank: “{_blank(sentence, term)}”",
                    "options": [],
                    "answer": {"answer": term, "acceptable": [term]},
                    "explanation": f"The missing term is “{term}”. Source: “{sentence}”",
                }
            elif qtype in ("short_answer", "conceptual", "application"):
                local_terms = [term] + [t for t in terms_in(sentence) if t.lower() != term.lower()][:2]
                if qtype == "short_answer":
                    prompt = f"In your own words, explain what the source says about “{term}”."
                elif qtype == "conceptual":
                    prompt = f"Concept check: why does “{term}” matter in this material? Use the source's reasoning."
                else:
                    prompt = f"Application: describe a realistic situation where you could use the idea of “{term}”. Compare your answer with the source."
                item = {
                    **base,
                    "prompt": prompt,
                    "options": [],
                    "answer": {"reference": sentence, "keywords": local_terms},
                    "explanation": f"A strong answer includes: “{sentence}”",
                }
            if not item:
                continue
            if item["prompt"].lower()[:90] in used_prompts:
                continue
            used_prompts.add(item["prompt"].lower()[:90])
            used_sentences.add(sentence)
            questions.append(item)
    return questions


def make_flashcards(chunks: list, count: int = 8) -> list[dict]:
    pool = _term_pool(chunks)
    cands = _candidates(chunks)
    scored: list[tuple[int, object, str, str]] = []
    for chunk, sentence in cands:
        term = _find_term(sentence, pool)
        if not term:
            continue
        low = sentence.lower()
        score = 0
        if re.search(r"\b(is|are|means|refers to|defined as|stands for|describes|represents|consists of)\b", low):
            score += 3
        score += min(len(term), 14) / 14
        if 60 <= len(sentence) <= 220:
            score += 1
        scored.append((score, chunk, sentence, term))
    scored.sort(key=lambda r: -r[0])
    cards: list[dict] = []
    seen_fronts: set[str] = set()
    for _, chunk, sentence, term in scored:
        front = f"What does the source say about “{term}”?"
        if front.lower() in seen_fronts:
            continue
        seen_fronts.add(front.lower())
        src = _source(chunk)
        cards.append({
            "front": front,
            "back": sentence,
            "concept": term,
            "source_chunk_id": src["chunk_id"],
            "source_label": src["label"],
            "source_quote": _sentence_quote(sentence),
        })
        if len(cards) >= count:
            break
    if len(cards) < count:
        for chunk, sentence in cands:
            if len(cards) >= count:
                break
            words = sentence.split()
            if len(words) < 8:
                continue
            front = "Recall the source: complete the idea — “" + " ".join(words[:6]) + " …”"
            if front.lower() in seen_fronts:
                continue
            seen_fronts.add(front.lower())
            src = _source(chunk)
            cards.append({
                "front": front,
                "back": sentence,
                "concept": top_terms(sentence, 1)[0] if top_terms(sentence, 1) else "Recall",
                "source_chunk_id": src["chunk_id"],
                "source_label": src["label"],
                "source_quote": _sentence_quote(sentence),
            })
    return cards[:count]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u00C0-\u024F\u0900-\u097F\u0C80-\u0CFF\s]", " ", (text or "").lower()).strip()


def evaluate_answer(question, answer) -> dict:
    """Return {score: 0..1, correct: bool, feedback: str}. `question` is a QuizQuestion or dict."""
    get = (lambda k, d=None: question.get(k, d)) if isinstance(question, dict) else (lambda k, d=None: getattr(question, k, d))
    qtype = get("type")
    expected = get("answer") or {}
    correct = False
    score = 0.0
    feedback = ""
    if answer is None or (isinstance(answer, str) and not answer.strip()):
        return {"score": 0.0, "correct": False, "feedback": "No answer was given."}
    if qtype == "mcq":
        try:
            idx = int(answer)
        except (TypeError, ValueError):
            idx = -1
        correct = idx == int(expected.get("answer_index", -1))
        score = 1.0 if correct else 0.0
        feedback = "Correct." if correct else f"Not quite. The correct option is “{expected.get('answer', '')}”."
    elif qtype == "true_false":
        val = answer if isinstance(answer, bool) else str(answer).strip().lower() in ("true", "1", "yes", "t")
        correct = val == bool(expected.get("answer"))
        score = 1.0 if correct else 0.0
        feedback = "Correct." if correct else f"The statement is {'true' if expected.get('answer') else 'false'}."
    elif qtype == "fill_blank":
        acceptable = [str(a) for a in (expected.get("acceptable") or [expected.get("answer", "")])]
        given = _norm(str(answer))
        ok = any(given == _norm(a) or (len(_norm(a)) >= 4 and _norm(a) in given.split()) for a in acceptable if a)
        correct = bool(ok)
        score = 1.0 if correct else 0.0
        feedback = "Correct." if correct else f"A correct answer is “{expected.get('answer', '')}”."
    else:
        keywords = [str(k) for k in (expected.get("keywords") or []) if str(k).strip()]
        given = _norm(str(answer))
        hits = [k for k in keywords if _norm(k) and _norm(k) in given.split()]
        ratio = len(hits) / max(1, min(len(keywords), 2))
        score = round(min(1.0, ratio), 2)
        correct = score >= 0.75
        if correct:
            feedback = "Good — your answer includes the key ideas from the source."
        elif hits:
            feedback = "Partly there. Add more of the key ideas shown in the reference answer."
        else:
            feedback = "Your answer does not yet match the key ideas in the source. Compare it with the reference."
    return {"score": score, "correct": correct, "feedback": feedback}
