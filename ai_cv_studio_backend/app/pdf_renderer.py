from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    HRFlowable,
    Image as RLImage,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

# Palettes inspirées des CV de référence du corpus (8 gabarits, 8 palettes).
PALETTES = {
    "classique": (colors.HexColor("#1F3A5F"), colors.HexColor("#EAF0F7")),
    "colonne_titres": (colors.HexColor("#14532D"), colors.HexColor("#E8F3EC")),
    "barre_gauche": (colors.HexColor("#7A1F3D"), colors.HexColor("#F7EBEF")),
    "barre_droite": (colors.HexColor("#2F3E46"), colors.HexColor("#ECF0EF")),
    "bandeau": (colors.HexColor("#1D5C96"), colors.HexColor("#E8F1FA")),
    "chronologie": (colors.HexColor("#4C2A85"), colors.HexColor("#F0ECF8")),
    "encadre": (colors.HexColor("#9A4222"), colors.HexColor("#F9EEE9")),
    "lisere": (colors.HexColor("#1A1A1A"), colors.HexColor("#EFEFEF")),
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

W, H = A4
MARGIN = 46
SIDEBAR_W = 176
TITLE_COL_W = 130


def _safe(value):
    if value is None:
        return ""
    return escape(str(value)).replace("\n", "<br/>")


def render_cv_pdf(cv: dict, output_path: str | Path, template_id="classique",
                  photo_path: str | None = None, photo_shape="square",
                  photo_placement="top_right", watermark=False):
    template_id = template_id if template_id in PALETTES else "classique"
    accent, light = PALETTES[template_id]
    is_sidebar = template_id.startswith("barre_")
    sidebar_left = template_id == "barre_gauche"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if is_sidebar:
        frame_x = SIDEBAR_W + 24 if sidebar_left else 30
        frame_w = W - SIDEBAR_W - 54
    elif template_id == "lisere":
        frame_x = 26
        frame_w = W - frame_x - MARGIN
    else:
        frame_x = MARGIN
        frame_w = W - 2 * MARGIN

    content_w = frame_w - TITLE_COL_W if template_id == "colonne_titres" else frame_w

    styles = getSampleStyleSheet()
    dark = colors.HexColor("#1E1E1E")
    gray = colors.HexColor("#555555")
    body_style = ParagraphStyle(
        "CVBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5,
        leading=13, textColor=dark, spaceAfter=4,
    )
    bullet_style = ParagraphStyle(
        "CVBullet", parent=body_style, leftIndent=12, firstLineIndent=0,
        bulletIndent=2, spaceAfter=2.5,
    )
    heading_style = ParagraphStyle(
        "CVHeading", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=11, leading=14, textColor=accent, spaceBefore=0, spaceAfter=0,
    )
    entry_title_style = ParagraphStyle(
        "CVEntryTitle", parent=body_style, fontName="Helvetica-Bold",
        fontSize=10.5, leading=13, spaceBefore=4, spaceAfter=1,
    )
    def para(text, style=body_style):
        return Paragraph(_safe(text), style)

    def bullet(text):
        return Paragraph(_safe(text), bullet_style, bulletText="•")

    facts = cv.get("candidate_facts") or {}
    if not isinstance(facts, dict):
        facts = {}
    name = str(facts.get("full_name") or "Nom du candidat")
    headline = str(facts.get("headline") or cv.get("target_role") or "")
    contact = facts.get("contact") or {}
    if not isinstance(contact, dict):
        contact = {}
    location = facts.get("location")
    contact_items = [str(contact[k]) for k in ("email", "phone", "website", "linkedin") if contact.get(k)]
    if location:
        contact_items.append(str(location))

    overrides = cv.get("section_overrides") or {}
    if not isinstance(overrides, dict):
        overrides = {}
    hidden = set(cv.get("hidden_sections") or [])
    sections = list(cv.get("section_order") or SECTION_LABELS.keys())

    def entry_flows(item):
        title = str(item.get("title") or "Expérience")
        org = item.get("organization") or item.get("context") or ""
        period = item.get("period") or ""
        line = " — ".join(str(x) for x in [title, org, period] if x)
        flows = [Paragraph(_safe(line), entry_title_style)]
        for contribution in item.get("personal_contribution") or []:
            flows.append(bullet(contribution))
        for outcome in item.get("outcomes_confirmed") or item.get("deliverables_confirmed") or []:
            flows.append(bullet(outcome))
        return flows

    def wrap_timeline(entries):
        tables = []
        for flows in entries:
            table = Table(
                [["", flows]],
                colWidths=[14, content_w - 14],
            )
            table.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBEFORE", (1, 0), (1, -1), 1.5, accent),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("LEFTPADDING", (1, 0), (1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            tables.append(table)
        return tables

    def section_content(section):
        if section in overrides and overrides.get(section) not in (None, ""):
            return [para(overrides[section])]
        if section == "professional_summary":
            text = cv.get("professional_summary")
            return [para(text)] if text else []
        if section == "skills":
            skills = cv.get("skills") or []
            text = " · ".join(
                str(s.get("name", "")) if isinstance(s, dict) else str(s)
                for s in skills if (s.get("name") if isinstance(s, dict) else s)
            )
            return [para(text)] if text else []
        if section == "experience":
            items = [
                item for item in (cv.get("experiences") or [])
                if isinstance(item, dict) and item.get("type") != "volunteering"
            ]
            entries = [entry_flows(item) for item in items]
            return wrap_timeline(entries) if template_id == "chronologie" else [f for flows in entries for f in flows]
        if section == "projects":
            items = [item for item in (cv.get("projects") or []) if isinstance(item, dict)]
            entries = [entry_flows(item) for item in items]
            return wrap_timeline(entries) if template_id == "chronologie" else [f for flows in entries for f in flows]
        if section == "education":
            flows = []
            for item in cv.get("education") or []:
                if isinstance(item, dict):
                    line = " — ".join(str(item.get(k)) for k in ("qualification", "institution", "period") if item.get(k))
                else:
                    line = str(item)
                if line:
                    flows.append(bullet(line))
            return flows
        if section == "certifications":
            flows = []
            for item in cv.get("certifications") or []:
                if isinstance(item, dict):
                    line = " — ".join(str(item.get(k)) for k in ("name", "issuer", "date") if item.get(k))
                else:
                    line = str(item)
                if line:
                    flows.append(bullet(line))
            return flows
        if section == "languages":
            parts = []
            for item in cv.get("languages") or []:
                if isinstance(item, dict):
                    parts.append(" — ".join(str(x) for x in (item.get("name"), item.get("level")) if x))
                else:
                    parts.append(str(item))
            text = " · ".join(p for p in parts if p)
            return [para(text)] if text else []
        if section == "volunteering":
            items = [
                item for item in (cv.get("experiences") or [])
                if isinstance(item, dict) and item.get("type") == "volunteering"
            ]
            entries = [entry_flows(item) for item in items]
            return wrap_timeline(entries) if template_id == "chronologie" else [f for flows in entries for f in flows]
        if section == "interests":
            raw = cv.get("interests") or []
            if isinstance(raw, (list, tuple)):
                text = ", ".join(str(x) for x in raw if x)
            else:
                text = str(raw or "")
            return [para(text)] if text else []
        return []

    sidebar_sections = {"languages", "certifications", "interests"} if is_sidebar else set()

    def heading_block(section, flows):
        label = SECTION_LABELS.get(section, section.replace("_", " ").title())
        if template_id == "colonne_titres":
            rows = [[Paragraph(_safe(label.upper()), heading_style), flows[0]]]
            rows += [["", flow] for flow in flows[1:]]
            table = Table(rows, colWidths=[TITLE_COL_W, content_w], splitByRow=1)
            table.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LINEABOVE", (0, 0), (-1, 0), 0.7, accent),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
            ]))
            return [CondPageBreak(70), table, Spacer(1, 10)]

        title_para = Paragraph(_safe(label.upper()), heading_style)
        if template_id in ("encadre", "bandeau"):
            table = Table([[title_para]], colWidths=[frame_w])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            heading = table
        elif template_id == "lisere":
            table = Table([[title_para]], colWidths=[frame_w])
            table.setStyle(TableStyle([
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, accent),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            heading = table
        else:
            table = Table([[title_para]], colWidths=[frame_w])
            table.setStyle(TableStyle([
                ("LINEBELOW", (0, 0), (-1, -1), 1, accent),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            heading = table
        return [CondPageBreak(90), Spacer(1, 8), heading, Spacer(1, 7), *flows]

    # --- En-tête -----------------------------------------------------------
    on_band = template_id == "bandeau"
    has_photo = bool(photo_path and Path(photo_path).exists())
    photo_in_sidebar = bool(is_sidebar and has_photo)
    header_photo_w = 76
    available_name_w = frame_w - (header_photo_w + 14 if has_photo and not photo_in_sidebar else 0)
    name_size = 27
    while name_size > 12 and stringWidth(name.upper(), "Helvetica-Bold", name_size) > available_name_w:
        name_size -= 0.5
    centered = template_id in ("classique", "encadre") and not has_photo
    align = TA_CENTER if centered else TA_LEFT
    name_style = ParagraphStyle(
        "CVName", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=name_size, leading=name_size * 1.2,
        textColor=colors.white if on_band else accent, alignment=align, spaceAfter=3,
    )
    headline_style = ParagraphStyle(
        "CVHeadline", parent=body_style, fontName="Helvetica",
        fontSize=12.5, leading=16,
        textColor=colors.white if on_band else dark, alignment=align, spaceAfter=3,
    )
    contact_style = ParagraphStyle(
        "CVContact", parent=body_style, fontSize=9, leading=12,
        textColor=colors.white if on_band else gray, alignment=align, spaceAfter=2,
    )
    header_flows = [Paragraph(_safe(name.upper()), name_style)]
    if headline:
        header_flows.append(Paragraph(_safe(headline), headline_style))
    header_flows.append(Spacer(1, 3))
    if not is_sidebar and contact_items:
        header_flows.append(Paragraph(_safe(" | ".join(contact_items)), contact_style))

    story = []
    if has_photo and not photo_in_sidebar:
        photo = RLImage(str(photo_path), width=27 * mm, height=32 * mm, kind="proportional", mask="auto")
        photo.hAlign = "RIGHT" if photo_placement != "top_left" else "LEFT"
        if photo_placement == "top_left":
            header_table = Table([[photo, header_flows]], colWidths=[header_photo_w + 8, frame_w - header_photo_w - 8])
        else:
            header_table = Table([[header_flows, photo]], colWidths=[frame_w - header_photo_w - 8, header_photo_w + 8])
        header_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(header_table)
    else:
        story.extend(header_flows)
    story.append(Spacer(1, 34 if on_band else 6))
    if not is_sidebar:
        story.append(HRFlowable(width="100%", thickness=1, color=accent, spaceBefore=2, spaceAfter=4))

    for section in sections:
        if section in hidden or section in sidebar_sections:
            continue
        flows = section_content(str(section))
        if not flows:
            continue
        story.extend(heading_block(str(section), flows))

    # --- Décor de page / barre latérale -----------------------------------
    side_heading_style = ParagraphStyle(
        "SideHeading", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=10, leading=13, textColor=accent, spaceAfter=4,
    )
    side_text_style = ParagraphStyle(
        "SideText", parent=body_style, fontSize=9, leading=12, spaceAfter=2,
    )

    def sidebar_blocks(page_number):
        blocks = []
        contact_lines = []
        for key in ("phone", "email"):
            if contact.get(key):
                contact_lines.append(str(contact[key]))
        if location:
            contact_lines.append(str(location))
        if page_number == 1:
            if contact_lines:
                blocks.append(("CONTACT", contact_lines))
            if "languages" not in hidden:
                lang_lines = []
                for item in cv.get("languages") or []:
                    if isinstance(item, dict):
                        lang_lines.append(" — ".join(str(x) for x in (item.get("name"), item.get("level")) if x))
                    elif item:
                        lang_lines.append(str(item))
                lang_lines = [line for line in lang_lines if line]
                if lang_lines:
                    blocks.append(("LANGUES", lang_lines))
            if "certifications" not in hidden:
                cert_lines = []
                for item in cv.get("certifications") or []:
                    if isinstance(item, dict):
                        cert_lines.append(str(item.get("name") or ""))
                    elif item:
                        cert_lines.append(str(item))
                cert_lines = [line for line in cert_lines if line]
                if cert_lines:
                    blocks.append(("CERTIFICATIONS", cert_lines))
        elif page_number == 2:
            if "interests" not in hidden:
                raw = cv.get("interests") or []
                items = [str(x) for x in raw if x] if isinstance(raw, (list, tuple)) else ([str(raw)] if raw else [])
                if items:
                    blocks.append(("CENTRES D'INTÉRÊT", items))
        else:
            short_contact = [str(contact[k]) for k in ("phone", "email") if contact.get(k)]
            if short_contact:
                blocks.append(("CONTACT", short_contact))
        return blocks

    def paint(canvas, doc):
        canvas.saveState()
        page_number = canvas.getPageNumber()
        if is_sidebar:
            sx = 0 if sidebar_left else W - SIDEBAR_W
            canvas.setFillColor(light)
            canvas.rect(sx, 0, SIDEBAR_W, H, stroke=0, fill=1)
            y = H - 48
            if page_number == 1 and photo_in_sidebar:
                try:
                    canvas.drawImage(
                        str(photo_path), sx + (SIDEBAR_W - 108) / 2, y - 118,
                        width=108, height=130, preserveAspectRatio=True, mask="auto",
                    )
                except Exception:
                    pass
                y -= 140
            for title, items in sidebar_blocks(page_number):
                for idx, text in enumerate([title, *items]):
                    style = side_heading_style if idx == 0 else side_text_style
                    paragraph = Paragraph(_safe(text), style)
                    _w, h = paragraph.wrap(SIDEBAR_W - 36, H)
                    y -= h
                    if y < 48:
                        break
                    paragraph.drawOn(canvas, sx + 18, y)
                    y -= 6
                y -= 18
                if y < 48:
                    break
        elif template_id == "bandeau" and page_number == 1:
            canvas.setFillColor(accent)
            canvas.rect(0, H - 128, W, 128, stroke=0, fill=1)
        elif template_id == "lisere":
            canvas.setFillColor(accent)
            canvas.rect(0, 0, 14, H, stroke=0, fill=1)
        elif template_id == "encadre":
            canvas.setStrokeColor(accent)
            canvas.setLineWidth(1.2)
            canvas.rect(22, 22, W - 44, H - 44)
        elif template_id == "classique":
            canvas.setStrokeColor(accent)
            canvas.setLineWidth(3)
            canvas.line(MARGIN, H - 24, W - MARGIN, H - 24)

        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#7A8793"))
        canvas.drawString(MARGIN, 25, "Uptone")
        canvas.drawRightString(frame_x + frame_w, 25, f"{name} · page {page_number}")
        if watermark:
            canvas.saveState()
            canvas.translate(W / 2, H / 2)
            canvas.rotate(35)
            canvas.setFillColor(colors.Color(0.75, 0.75, 0.75, alpha=0.25))
            canvas.setFont("Helvetica-Bold", 32)
            canvas.drawCentredString(0, 0, "APERÇU")
            canvas.restoreState()
        canvas.restoreState()

    doc = BaseDocTemplate(
        str(output_path), pagesize=A4,
        title=f"CV - {name}", author=name,
        leftMargin=frame_x, rightMargin=W - frame_x - frame_w,
        topMargin=42, bottomMargin=46,
    )
    frame = Frame(
        frame_x, 46, frame_w, H - 88,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    doc.addPageTemplates([PageTemplate(id="cv", frames=[frame], onPage=paint)])
    doc.build(story)
    return str(output_path)
