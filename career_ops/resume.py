"""Canonical resume selection, layout, and text-layer verification."""

from hashlib import sha256
from io import BytesIO
import re
import unicodedata

from .inputs import InputError


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def phrase_in(phrase, text):
    phrase = normalized(phrase)
    if not phrase:
        return False
    # Bound words and common skill suffixes, including C, C++ and C#.
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?![\w+#])", normalized(text)) is not None


def taxonomy(job, profile):
    requested = {}
    for phrase in job["keywords"]:
        requested.setdefault(normalized(phrase), phrase)
    for skill in profile["skills"]:
        if skill not in profile.get("memory", {}).get("omit_skills", []) and phrase_in(skill, job["description"]):
            requested.setdefault(normalized(skill), skill)
    return {"terms": list(requested.values()),
            "interpretation": "user-provided keywords and literal skill mentions"}


def compose(profile, terms, settings):
    rows = []
    omitted = []

    def add(text, path=None, style="body", keep_next=False):
        rows.append({"text": text, "source": path, "style": style, "keep_next": keep_next})

    def choose(group, content, name):
        items = profile[group]
        preferences = profile.get("memory", {})
        keep = set(preferences.get(f"keep_{group}", []))
        hide = set(preferences.get(f"omit_{group}", []))
        ranked = [(i, item, sum(phrase_in(term, content(item)) for term in terms))
                  for i, item in enumerate(items) if name(item) not in hide]
        omitted.extend(f"/{group}/{i}" for i, item in enumerate(items) if name(item) in hide)
        if settings.tailoring == "preserve":
            return ranked
        if settings.tailoring == "select" and any(row[2] for row in ranked):
            omitted.extend(f"/{group}/{i}" for i, item, score in ranked if not score and name(item) not in keep)
            ranked = [row for row in ranked if row[2] or name(row[1]) in keep]
        return sorted(ranked, key=lambda row: (-row[2], row[0]))

    def bullets(entry, base):
        for i, text in enumerate(entry.get("bullets", [])):
            add(text, f"{base}/bullets/{i}", "bullet")

    person = profile["candidate"]
    add(person["name"], "/candidate/name", "name", True)
    if "headline" in person:
        add(person["headline"], "/candidate/headline", keep_next=True)
    add(person["email"], "/candidate/email")
    if "phone" in person:
        add(person["phone"], "/candidate/phone")
    for i, link in enumerate(person["links"]):
        add(link, f"/candidate/links/{i}")
    if "summary" in profile:
        add("Summary", style="heading", keep_next=True)
        add(profile["summary"], "/summary")
    skills = choose("skills", lambda item: item, lambda item: item)
    if skills:
        add("Skills", style="heading", keep_next=True)
        # Use one line when it fits, retaining a pointer for each source item.
        rows.append({"text": ", ".join(item for _, item, _ in skills),
                     "source": [f"/skills/{i}" for i, _, _ in skills],
                     "style": "body", "keep_next": False})

    for group, heading, keys in (
        ("experience", "Experience", ("title", "organization", "kind", "dates")),
        ("education", "Education", ("degree", "institution", "dates", "status")),
    ):
        if profile[group]:
            add(heading, style="heading", keep_next=True)
        for i, entry in enumerate(profile[group]):
            base = f"/{group}/{i}"
            lines = [key for key in keys if key in entry]
            add(" | ".join(entry[key] for key in lines),
                [f"{base}/{key}" for key in lines], "entry", bool(entry["bullets"]))
            bullets(entry, base)

    projects = choose("projects", lambda item: " ".join([item["name"], *item["bullets"]]), lambda item: item["name"])
    if projects:
        add("Projects", style="heading", keep_next=True)
        for i, entry, _ in projects:
            base = f"/projects/{i}"
            add(f"{entry['name']} | {entry['kind']}", [f"{base}/name", f"{base}/kind"], "entry",
                bool(entry.get("url") or entry["bullets"]))
            if "url" in entry:
                add(entry["url"], f"{base}/url")
            bullets(entry, base)

    for i, section in enumerate(profile["additional_sections"]):
        base = f"/additional_sections/{i}"
        add(section["heading"], f"{base}/heading", "heading", True)
        for j, line in enumerate(section["lines"]):
            add(line, f"{base}/lines/{j}")

    return {"tailoring": settings.tailoring, "rows": rows, "omitted_source_paths": omitted}


def review(draft, profile, terms, settings):
    expected = compose(profile, terms, settings)
    if draft != expected:
        raise InputError("Resume content differs from the permitted canonical selection.")
    return {"canonical_match": True, "policy": settings.tailoring,
            "omitted_source_paths": draft["omitted_source_paths"]}


def typefaces(font_bytes):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if font_bytes is None:
        return "Helvetica", "Helvetica-Bold", None
    name = "UserFont-" + sha256(font_bytes).hexdigest()[:16]
    try:
        font = TTFont(name, BytesIO(font_bytes))
        pdfmetrics.registerFont(font)
    except Exception as exc:
        raise InputError("resume/font.ttf: supply a valid static TrueType font with embedding rights.") from exc
    return name, name, font.face.charToGlyph


def place(rows, settings, font_bytes):
    from reportlab.lib.pagesizes import A4, LETTER
    from reportlab.pdfbase.pdfmetrics import stringWidth

    body, bold, glyphs = typefaces(font_bytes)
    size = A4 if settings.paper == "a4" else LETTER
    width, height = size
    margin = 49
    styles = {
        "name": (bold, 22, 29, 0, 0),
        "heading": (bold, 12, 17, 10, 0),
        "entry": (bold, 10.5, 15, 6, 0),
        "body": (body, 10.5, 15, 0, 0),
        "bullet": (body, 10.5, 15, 0, 12),
    }

    def wrap(row, style):
        face, points, _, _, indent = style
        text = row["text"]
        if glyphs is None:
            try:
                text.encode("cp1252")
            except UnicodeError as exc:
                raise InputError(f"Resume text at {row['source']} needs a compatible resume/font.ttf.") from exc
        elif any(not glyphs.get(ord(char)) for char in text):
            raise InputError(f"resume/font.ttf lacks a glyph needed at {row['source']}.")
        available = width - 2 * margin - indent
        line = ""
        lines = []
        for word in text.split():
            if stringWidth(word, face, points) > available:
                raise InputError(f"Resume text at {row['source']} contains a word or link too wide for the page.")
            combined = f"{line} {word}" if line else word
            if stringWidth(combined, face, points) > available:
                lines.append(line)
                line = word
            else:
                line = combined
        if line:
            lines.append(line)
        return lines

    blocks = [(row, styles[row["style"]], wrap(row, styles[row["style"]])) for row in rows]
    pages = [[]]
    y = height - margin
    for i, (row, (face, points, step, before, indent), lines) in enumerate(blocks):
        reserve = before + step * len(lines)
        following = i + 1
        while blocks[following - 1][0]["keep_next"] and following < len(blocks):
            following_style = blocks[following][1]
            reserve += following_style[2] * len(blocks[following][2]) + following_style[3]
            following += 1
        if y - reserve < margin and pages[-1]:
            pages.append([])
            y = height - margin
        y -= before
        for line_index, line in enumerate(lines):
            y -= step
            if y < margin:
                pages.append([])
                y = height - margin - step
            bullet = row["style"] == "bullet" and line_index == 0
            pages[-1].append((face, points, margin + indent, y, line, bullet))
        if len(pages) > settings.max_pages:
            raise InputError(f"Resume exceeds max_pages = {settings.max_pages}. Edit the confirmed "
                             "content or change the tailoring/page settings, then start a fresh run.")
    return size, pages


def render_pdf(draft, settings, font_bytes):
    from reportlab.pdfgen.canvas import Canvas

    size, pages = place(draft["rows"], settings, font_bytes)
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=size, invariant=True, pageCompression=1)
    canvas.setTitle("Resume")
    for page in pages:
        for face, points, x, y, line, bullet in page:
            if bullet:
                canvas.circle(x - 8, y + 3.5, 1.3, stroke=0, fill=1)
            canvas.setFont(face, points)
            canvas.drawString(x, y, line)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def verify_pdf(pdf, draft, settings, terms):
    from pypdf import PdfReader

    try:
        parsed = PdfReader(BytesIO(pdf), strict=True)
        pages = [page.extract_text() for page in parsed.pages]
    except Exception as exc:
        raise InputError("The PDF could not be read or its text layer could not be extracted.") from exc
    if not 1 <= len(pages) <= settings.max_pages or not all(page.strip() for page in pages):
        raise InputError("The PDF has an empty page or exceeds the configured page limit.")
    extracted = " ".join(pages)
    expected = " ".join(row["text"] for row in draft["rows"])
    if " ".join(extracted.split()) != " ".join(expected.split()):
        raise InputError("The PDF text does not match the canonical resume. Check spelling, font and script support.")
    return {
        "pages": len(pages),
        "canonical_text_match": True,
        "mentioned_terms": [term for term in terms if phrase_in(term, extracted)],
        "unmentioned_terms": [term for term in terms if not phrase_in(term, extracted)],
    }
