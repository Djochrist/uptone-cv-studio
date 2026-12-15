from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    Image as RLImage, HRFlowable, KeepTogether
)
from reportlab.pdfbase.pdfmetrics import stringWidth

PALETTES = {
    "classique": colors.HexColor("#243447"),
    "colonne_titres": colors.HexColor("#2457A6"),
    "barre_gauche": colors.HexColor("#168477"),
    "barre_droite": colors.HexColor("#5A4B81"),
    "bandeau": colors.HexColor("#205B82"),
    "chronologie": colors.HexColor("#B56832"),
    "encadre": colors.HexColor("#414B57"),
    "lisere": colors.HexColor("#168C91"),
}
SECTION_LABELS = {
    "professional_summary": "Profil professionnel",
    "skills": "Compétences",
    "experience": "Expériences",
    "projects": "Projets et réalisations",
    "education": "Formation",
    "certifications": "Certifications",
    "languages": "Langues",
    "volunteering": "Engagement et bénévolat",
    "interests": "Centres d'intérêt",
}

def _safe(value):
    if value is None:
        return ""
    return escape(str(value)).replace("\n", "<br/>")

def _paragraph(text, style):
    return Paragraph(_safe(text), style)

def render_cv_pdf(cv: dict, output_path: str | Path, template_id="classique",
                  photo_path: str | None = None, photo_shape="square",
                  photo_placement="top_right", watermark=False):
    accent = PALETTES.get(template_id, PALETTES["classique"])
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CVTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=20, leading=24, textColor=accent, alignment=TA_LEFT,
        spaceAfter=3
    )
    meta_style = ParagraphStyle(
        "Meta", parent=styles["Normal"], fontSize=8.5, leading=12,
        textColor=colors.HexColor("#536170"), spaceAfter=2
    )
    heading_style = ParagraphStyle(
        "SectionHeading", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=10.5, leading=13, textColor=accent, spaceBefore=10, spaceAfter=4,
        keepWithNext=True
    )
    body_style = ParagraphStyle(
        "CVBody", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=9, leading=13, textColor=colors.HexColor("#263238"),
        spaceAfter=3
    )
    small_style = ParagraphStyle(
        "Small", parent=body_style, fontSize=8, leading=11,
        textColor=colors.HexColor("#536170")
    )
    bullet_style = ParagraphStyle(
        "Bullet", parent=body_style, leftIndent=10, firstLineIndent=-7,
        bulletIndent=0, spaceAfter=2
    )

    def draw_page(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(accent)
        canvas.setLineWidth(3 if template_id in ("barre_gauche", "lisere") else 1.2)
        if template_id == "barre_droite":
            canvas.line(w-8*mm, 0, w-8*mm, h)
        elif template_id == "barre_gauche":
            canvas.line(8*mm, 0, 8*mm, h)
        elif template_id == "bandeau":
            canvas.setFillColor(accent)
            canvas.rect(0, h-7*mm, w, 7*mm, stroke=0, fill=1)
        else:
            canvas.line(17*mm, h-13*mm, w-17*mm, h-13*mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#7A8793"))
        canvas.drawString(17*mm, 9*mm, "AI CV Studio")
        canvas.drawRightString(w-17*mm, 9*mm, f"{doc.page}")
        if watermark:
            canvas.saveState()
            canvas.translate(w/2, h/2)
            canvas.rotate(35)
            canvas.setFillColor(colors.Color(0.75, 0.75, 0.75, alpha=0.25))
            canvas.setFont("Helvetica-Bold", 32)
            canvas.drawCentredString(0, 0, "APERÇU")
            canvas.restoreState()
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        rightMargin=18*mm, leftMargin=18*mm,
        topMargin=21*mm, bottomMargin=17*mm,
        title="CV - AI CV Studio",
        author="AI CV Studio"
    )
    story = []
    facts = cv.get("candidate_facts") or {}
    name = facts.get("full_name") or "Nom du candidat"
    headline = facts.get("headline") or cv.get("target_role") or ""
    contact = facts.get("contact") or {}
    contact_items = []
    for key in ("email", "phone", "website", "linkedin"):
        if contact.get(key):
            contact_items.append(str(contact[key]))
    if facts.get("location"):
        contact_items.append(str(facts["location"]))

    left = [Paragraph(_safe(name), title_style)]
    if headline:
        left.append(Paragraph(_safe(headline), meta_style))
    if contact_items:
        left.append(Paragraph(_safe(" · ".join(contact_items)), meta_style))

    header_cells = [left]
    if photo_path and Path(photo_path).exists():
        try:
            photo = RLImage(
                str(photo_path), width=27*mm, height=32*mm,
                kind="proportional", mask="auto"
            )
            photo.hAlign = "RIGHT"
            header_cells.append(photo)
        except Exception:
            pass
    if len(header_cells) == 2:
        if photo_placement == "top_left":
            cells = [[header_cells[1], header_cells[0]]]
            widths = [30*mm, 145*mm]
        else:
            cells = [[header_cells[0], header_cells[1]]]
            widths = [145*mm, 30*mm]
        header = Table(cells, colWidths=widths)
        header.setStyle(TableStyle([
            ("VALIGN", (0,0), (-1,-1), "TOP"),
            ("ALIGN", (1,0), (1,0), "RIGHT" if photo_placement != "top_left" else "LEFT"),
            ("LEFTPADDING", (0,0), (-1,-1), 0),
            ("RIGHTPADDING", (0,0), (-1,-1), 0),
            ("BOTTOMPADDING", (0,0), (-1,-1), 6),
        ]))
        story.append(header)
    else:
        story.extend(left)
    story.append(HRFlowable(width="100%", thickness=1, color=accent, spaceBefore=4, spaceAfter=5))

    overrides = cv.get("section_overrides") or {}
    hidden = set(cv.get("hidden_sections") or [])
    sections = cv.get("section_order") or list(SECTION_LABELS)

    def add_bullet(text):
        story.append(Paragraph("• " + _safe(text), bullet_style))

    def format_experience(item):
        title = item.get("title", "Expérience")
        org = item.get("organization") or item.get("context") or ""
        period = item.get("period") or ""
        line = " — ".join(x for x in [title, org, period] if x)
        story.append(Paragraph(f"<b>{_safe(line)}</b>", body_style))
        for contribution in item.get("personal_contribution") or []:
            add_bullet(contribution)
        for outcome in item.get("outcomes_confirmed") or item.get("deliverables_confirmed") or []:
            add_bullet(outcome)

    for section in sections:
        if section in hidden:
            continue
        label = SECTION_LABELS.get(section, section.replace("_", " ").title())
        content = overrides.get(section)
        if section == "professional_summary":
            content = content or cv.get("professional_summary")
        if section == "skills" and not content:
            skills = cv.get("skills") or []
            content = " · ".join(
                s.get("name", "") if isinstance(s, dict) else str(s) for s in skills
            )
        if section == "experience" and not content:
            items = [
                item for item in (cv.get("experiences") or [])
                if item.get("type") != "volunteering"
            ]
            if items:
                story.append(Paragraph(_safe(label), heading_style))
                for item in items:
                    format_experience(item)
                continue
        if section == "projects" and not content:
            items = cv.get("projects") or []
            if items:
                story.append(Paragraph(_safe(label), heading_style))
                for item in items:
                    format_experience(item)
                continue
        if section == "education" and not content:
            rows = cv.get("education") or []
            if rows:
                story.append(Paragraph(_safe(label), heading_style))
                for item in rows:
                    line = " — ".join(str(item.get(k)) for k in ("qualification","institution","period") if item.get(k))
                    if line:
                        add_bullet(line)
                continue
        if section == "certifications" and not content:
            rows = cv.get("certifications") or []
            if rows:
                story.append(Paragraph(_safe(label), heading_style))
                for item in rows:
                    line = " — ".join(str(item.get(k)) for k in ("name","issuer","date") if item.get(k))
                    if line:
                        add_bullet(line)
                continue
        if section == "languages" and not content:
            rows = cv.get("languages") or []
            if rows:
                content = " · ".join(
                    " — ".join(str(x) for x in [i.get("name"), i.get("level")] if x)
                    for i in rows
                )
        if section == "volunteering" and not content:
            items = [x for x in cv.get("experiences", []) if x.get("type") == "volunteering"]
            if items:
                story.append(Paragraph(_safe(label), heading_style))
                for item in items:
                    format_experience(item)
                continue
        if content:
            story.append(Paragraph(_safe(label), heading_style))
            story.append(Paragraph(_safe(content), body_style))

    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    return str(output_path)
