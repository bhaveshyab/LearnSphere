"""Knowledge exports: Markdown, text, JSON, PDF, Obsidian ZIP, Anki TSV and Readwise CSV."""
import csv
import io
import json
import re
import zipfile
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape as xml_escape


def _lesson_text(lesson, index: int) -> str:
    c = lesson.content or {}
    lines = [f"## {index}. {lesson.title}", ""]
    if lesson.summary:
        lines += [f"*{lesson.summary}*", ""]
    intro = c.get("introduction") or {}
    if isinstance(intro, dict) and intro.get("text"):
        lines += [intro["text"], ""]
    if c.get("objectives"):
        lines += ["**Learning objectives**", ""] + [f"- {o}" for o in c["objectives"]] + [""]
    lines += ["**Explanation**", ""]
    for b in c.get("explanation") or []:
        if isinstance(b, dict) and b.get("text"):
            lines += [b["text"], ""]
            for cite in b.get("citations") or []:
                lines += [f"> Source: {cite.get('label', 'Source')} — “{cite.get('quote', '')}”", ""]
    if c.get("key_concepts"):
        lines += ["**Key concepts**", ""]
        for kc in c["key_concepts"]:
            lines.append(f"- **{kc.get('term')}** — {kc.get('definition')}")
        lines.append("")
    if c.get("examples"):
        lines += ["**Examples**", ""]
        for b in c["examples"]:
            if isinstance(b, dict) and b.get("text"):
                lines.append(f"- {b['text']}")
        lines.append("")
    apps = c.get("applications") or {}
    if isinstance(apps, dict) and apps.get("text"):
        lines += ["**Real-world application**", "", apps["text"], ""]
    if c.get("takeaways"):
        lines += ["**Takeaways**", ""]
        for b in c["takeaways"]:
            if isinstance(b, dict) and b.get("text"):
                lines.append(f"- {b['text']}")
                for cite in b.get("citations") or []:
                    lines.append(f"  - Source: {cite.get('label', 'Source')} — “{cite.get('quote', '')}”")
        lines.append("")
    if c.get("practice"):
        lines += ["**Knowledge check**", ""]
        for i, q in enumerate(c["practice"], 1):
            lines.append(f"{i}. ({q.get('type', 'question')}) {q.get('prompt', '')}")
            if q.get("options"):
                lines.append("   Options: " + " | ".join(str(o) for o in q["options"]))
            ans = q.get("answer") or {}
            if "answer_index" in ans and q.get("options"):
                lines.append(f"   Answer: {q['options'][ans['answer_index']] if ans['answer_index'] < len(q['options']) else ans.get('answer', '')}")
            elif "answer" in ans:
                lines.append(f"   Answer: {ans['answer']}")
            elif "reference" in ans:
                lines.append(f"   Reference answer: {ans['reference']}")
            if q.get("explanation"):
                lines.append(f"   Why: {q['explanation']}")
            if q.get("source_label"):
                lines.append(f"   Source: {q['source_label']} — “{q.get('source_quote', '')}”")
        lines.append("")
    if c.get("flashcards"):
        lines += ["**Flashcards**", ""]
        for card in c["flashcards"]:
            lines += [f"- **Q:** {card.get('front', '')}", f"  **A:** {card.get('back', '')}"]
        lines.append("")
    action = c.get("action") or {}
    if action.get("title"):
        lines += ["**Practical action**", "", f"**{action['title']}** — {action.get('description', '')}", ""]
    if lesson.generation_note:
        lines += [f"*Generation note: {lesson.generation_note}*", ""]
    return "\n".join(lines)


def course_markdown(course, chapters, lessons) -> str:
    lines = [f"# {course.title}", "", f"> {course.description or ''}", ""]
    lines += [f"**Difficulty:** {course.difficulty}  ", f"**Language:** {course.language}  ",
              f"**Mode:** {course.mode}  ", f"**Estimated time:** {course.estimated_minutes} minutes", ""]
    if course.overview:
        lines += ["## Overview", "", course.overview, ""]
    if course.objectives:
        lines += ["## Learning objectives", ""] + [f"- {o}" for o in course.objectives] + [""]
    if course.generation_note:
        lines += [f"*{course.generation_note}*", ""]
    by_ch = {}
    for l in lessons:
        by_ch.setdefault(l.chapter_id, []).append(l)
    idx = 1
    chs = sorted(chapters, key=lambda c: c.position)
    for ci, ch in enumerate(chs, 1):
        lines += [f"# Chapter {ci}: {ch.title}", "", ch.summary or "", ""]
        for l in by_ch.get(ch.id, []):
            lines += [_lesson_text(l, idx), ""]
            idx += 1
    loose = [l for l in lessons if not l.chapter_id or l.chapter_id not in {c.id for c in chs}]
    for l in loose:
        lines += [_lesson_text(l, idx), ""]
        idx += 1
    lines += ["---", "", f"Exported from LearnSphere on {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}.", ""]
    return "\n".join(lines)


def course_json(course, chapters, lessons, quiz=None, deck=None) -> str:
    by_ch = {}
    for l in lessons:
        by_ch.setdefault(l.chapter_id, []).append(l)
    data = {
        "title": course.title, "description": course.description, "overview": course.overview,
        "objective": course.objective, "difficulty": course.difficulty, "language": course.language,
        "mode": course.mode, "generation_note": course.generation_note, "estimated_minutes": course.estimated_minutes,
        "objectives": course.objectives or [],
        "chapters": [{"title": ch.title, "summary": ch.summary, "lessons": [
            {"title": l.title, "summary": l.summary, "position": l.position, "content": l.content,
             "generation_note": l.generation_note} for l in by_ch.get(ch.id, [])]} for ch in sorted(chapters, key=lambda c: c.position)],
        "exported_at": datetime.utcnow().isoformat() + "Z", "source": "LearnSphere",
    }
    if quiz:
        data["quiz"] = {"title": quiz.title, "questions": [
            {"type": q.type, "prompt": q.prompt, "options": q.options, "answer": q.answer, "explanation": q.explanation,
             "concept": q.concept, "source_label": q.source_label, "source_quote": q.source_quote} for q in quiz.questions]}
    if deck:
        data["flashcards"] = [{"front": c.front, "back": c.back, "concept": c.concept, "source_label": c.source_label,
                               "source_quote": c.source_quote} for c in deck.cards]
    return json.dumps(data, ensure_ascii=False, indent=2)


def _pdf_paragraph(text: str, style) -> Paragraph:
    return Paragraph(xml_escape(str(text)).replace("\n", "<br/>"), style)


def course_pdf(course, chapters, lessons) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title=course.title, author="LearnSphere")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("LSTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, spaceAfter=10, textColor="#3E2B22")
    h1 = ParagraphStyle("LSH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=19, spaceBefore=12, spaceAfter=6, textColor="#6F4E37")
    h2 = ParagraphStyle("LSH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=8, spaceAfter=4, textColor="#3E2B22")
    body = ParagraphStyle("LSBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=10, leading=14, spaceAfter=5, textColor="#352820")
    small = ParagraphStyle("LSSmall", parent=body, fontSize=8.5, leading=11, textColor="#887565")
    story = [Paragraph(xml_escape(course.title), title), _pdf_paragraph(course.description or "", body),
             _pdf_paragraph(f"Difficulty: {course.difficulty} | Language: {course.language} | Mode: {course.mode} | {course.estimated_minutes} min", small),
             Spacer(1, 6)]
    if course.overview:
        story += [Paragraph("Overview", h1), _pdf_paragraph(course.overview, body)]
    if course.objectives:
        story += [Paragraph("Learning objectives", h1)] + [_pdf_paragraph("• " + o, body) for o in course.objectives]
    by_ch = {}
    for l in lessons:
        by_ch.setdefault(l.chapter_id, []).append(l)
    idx = 1
    for ci, ch in enumerate(sorted(chapters, key=lambda c: c.position), 1):
        story.append(Paragraph(f"Chapter {ci}: {xml_escape(ch.title)}", h1))
        if ch.summary:
            story += [_pdf_paragraph(ch.summary, body)]
        for l in by_ch.get(ch.id, []):
            story.append(_pdf_paragraph(f"{idx}. {l.title}", h2))
            idx += 1
            c = l.content or {}
            intro = c.get("introduction") or {}
            if isinstance(intro, dict) and intro.get("text"):
                story.append(_pdf_paragraph(intro["text"], body))
            for b in c.get("explanation") or []:
                if isinstance(b, dict) and b.get("text"):
                    story.append(_pdf_paragraph(b["text"], body))
                    for cite in b.get("citations") or []:
                        story.append(_pdf_paragraph(f"Source: {cite.get('label', '')} — {cite.get('quote', '')}", small))
            if c.get("key_concepts"):
                story.append(Paragraph("Key concepts", h2))
                for kc in c["key_concepts"]:
                    story.append(_pdf_paragraph(f"• {kc.get('term')}: {kc.get('definition')}", body))
            if c.get("takeaways"):
                story.append(Paragraph("Takeaways", h2))
                for b in c["takeaways"]:
                    if isinstance(b, dict) and b.get("text"):
                        story.append(_pdf_paragraph("• " + b["text"], body))
            if c.get("practice"):
                story.append(Paragraph("Knowledge check", h2))
                for i, q in enumerate(c["practice"], 1):
                    story.append(_pdf_paragraph(f"{i}. {q.get('prompt', '')}", body))
                    ans = q.get("answer") or {}
                    if "answer_index" in ans and q.get("options"):
                        story.append(_pdf_paragraph("Answer: " + str(q["options"][ans["answer_index"]]), small))
                    elif "answer" in ans:
                        story.append(_pdf_paragraph("Answer: " + str(ans["answer"]), small))
                    elif "reference" in ans:
                        story.append(_pdf_paragraph("Reference: " + str(ans["reference"]), small))
            action = c.get("action") or {}
            if action.get("title"):
                story.append(_pdf_paragraph(f"Practical action: {action['title']} — {action.get('description', '')}", body))
            story.append(Spacer(1, 4))
    story += [Spacer(1, 10), _pdf_paragraph("Exported from LearnSphere. Source quotes are shown with their locators.", small)]
    doc.build(story)
    return buf.getvalue()


def obsidian_zip(course, chapters, lessons) -> bytes:
    buf = io.BytesIO()
    safe = lambda s: re.sub(r'[\\/:*?"<>|]+', "-", s or "").strip()[:80] or "Untitled"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"LearnSphere/{safe(course.title)}/00 Course Map.md", course_markdown(course, chapters, lessons))
        by_ch = {}
        for l in lessons:
            by_ch.setdefault(l.chapter_id, []).append(l)
        for ci, ch in enumerate(sorted(chapters, key=lambda c: c.position), 1):
            for li, l in enumerate(by_ch.get(ch.id, []), 1):
                c = l.content or {}
                concepts = [kc.get("term") for kc in c.get("key_concepts") or [] if kc.get("term")]
                links = "\n".join(f"- [[{safe(k)}]]" for k in concepts)
                sources = []
                for cite in _all_cites(c):
                    sources.append(f"- {cite.get('label', 'Source')}: “{cite.get('quote', '')}”")
                fm = (f"---\ntitle: \"{l.title.replace(chr(34), chr(39))}\"\ncourse: \"{course.title.replace(chr(34), chr(39))}\"\n"
                      f"chapter: \"{ch.title.replace(chr(34), chr(39))}\"\nlanguage: {l.language}\n"
                      f"mode: {l.mode}\ntags: [learnsphere, {course.category.lower().replace(' ', '-')}]\n---\n\n")
                note = fm + _lesson_text(l, li) + "\n\n## Concept links\n\n" + (links or "- No extracted concepts") + "\n\n## Sources\n\n" + ("\n".join(dict.fromkeys(sources)) or "- Curated material without chunk citations") + "\n"
                z.writestr(f"LearnSphere/{safe(course.title)}/{ci:02d} {safe(ch.title)}/{li:02d} {safe(l.title)}.md", note)
            # concept notes connect lessons
            for l in by_ch.get(ch.id, []):
                for kc in (l.content or {}).get("key_concepts") or []:
                    term = kc.get("term")
                    if term:
                        z.writestr(f"LearnSphere/{safe(course.title)}/Concepts/{safe(term)}.md",
                                   f"# {term}\n\n## Definition\n\n{kc.get('definition', '')}\n\n## Appears in\n\n- [[{safe(l.title)}]]\n")
        z.writestr("LearnSphere/README.md", f"# {course.title}\n\nExported from LearnSphere for Obsidian.\nOpen this folder as a vault. Concept notes are linked with [[wikilinks]].\n")
    return buf.getvalue()


def _all_cites(content: dict):
    out = []
    for key in ("explanation", "examples", "takeaways"):
        for b in content.get(key) or []:
            if isinstance(b, dict):
                out += [c for c in b.get("citations") or [] if isinstance(c, dict)]
    for b in [content.get("introduction"), content.get("applications")]:
        if isinstance(b, dict):
            out += [c for c in b.get("citations") or [] if isinstance(c, dict)]
    for kc in content.get("key_concepts") or []:
        out += [c for c in kc.get("citations") or [] if isinstance(c, dict)]
    return out


def anki_tsv(deck) -> str:
    """Anki-compatible tab-separated import with its modern header."""
    lines = ["#separator:tab", "#html:false", "#notetype:Basic", "#deck:" + deck.title.replace("\t", " "), "#columns:Front\tBack\tConcept\tSource"]
    for c in deck.cards:
        back = c.back.replace("\t", " ").replace("\n", "<br>")
        if c.source_label:
            back += f"<br><br><i>Source: {c.source_label}: {c.source_quote}</i>"
        lines.append("\t".join([c.front.replace("\t", " ").replace("\n", "<br>"), back, c.concept.replace("\t", " "), c.source_label.replace("\t", " ")]))
    return "\n".join(lines) + "\n"


def readwise_csv(course, lessons) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Title", "Author", "Category", "Location", "Highlight", "Note", "Source URL", "Tags"])
    for l in lessons:
        c = l.content or {}
        idx = 0
        for b in c.get("takeaways") or []:
            if not isinstance(b, dict):
                continue
            for cite in b.get("citations") or [{}]:
                idx += 1
                w.writerow([course.title, "LearnSphere", "books", cite.get("label") or f"Lesson {l.position + 1}",
                            cite.get("quote") or b.get("text", ""), b.get("text", ""), "",
                            "learnsphere,curated,course"])
        for cite in _all_cites(c)[:2]:
            idx += 1
            w.writerow([course.title, "LearnSphere", "articles", cite.get("label", ""), cite.get("quote", ""),
                        f"From lesson: {l.title}", "", "learnsphere,source"])
    return buf.getvalue()
