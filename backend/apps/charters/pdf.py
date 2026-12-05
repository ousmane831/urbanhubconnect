"""PDF des Chartes : version de lecture (à joindre à l'envoi), version signée (texte, signataire, référence, date, empreinte)
et version contre-signée par le réseau."""
import base64
import io
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import MENTION

LOGO = Path(__file__).resolve().parent.parent / "events" / "badge_assets" / "logo.png"
NAVY, GREEN, GREY = colors.HexColor("#0E2240"), colors.HexColor("#1E5C3F"), colors.HexColor("#5B6676")
S = {
    "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=NAVY, spaceAfter=2),
    "sub": ParagraphStyle("s", fontName="Helvetica", fontSize=10.5, leading=14, textColor=GREY, spaceAfter=2),
    "meta": ParagraphStyle("m", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=GREEN, spaceAfter=10),
    "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=GREEN, spaceBefore=8, spaceAfter=3),
    "p": ParagraphStyle("p", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=5),
    "li": ParagraphStyle("li", fontName="Helvetica", fontSize=10, leading=14, leftIndent=12, bulletIndent=2, spaceAfter=2),
    "small": ParagraphStyle("sm", fontName="Helvetica", fontSize=8.5, leading=11, textColor=GREY),
    "foot": ParagraphStyle("f", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=GREEN, alignment=TA_CENTER, spaceBefore=10),
}


def _inline(text):
    """Texte simple : **gras** autorisé, le reste échappé."""
    parts = escape(text).split("**")
    return "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))


def body_flowables(body):
    out = []
    for block in [b.strip() for b in body.replace("\r\n", "\n").split("\n\n") if b.strip()]:
        lines = block.split("\n")
        if lines[0].startswith("## "):
            out.append(Paragraph(_inline(lines[0][3:]), S["h"]))
            lines = lines[1:]
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith("- "):
                out.append(Paragraph(_inline(line[2:]), S["li"], bulletText="•"))
            else:
                out.append(Paragraph(_inline(line), S["p"]))
    return out


def _signature_image(data_url, width=55 * mm):
    if not data_url or "," not in data_url:
        return None
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1])
        from PIL import Image as PILImage
        with PILImage.open(io.BytesIO(raw)) as im:
            w, h = im.size
        height = min(width * h / float(w or 1), 25 * mm)
        return Image(io.BytesIO(raw), width=height * w / float(h or 1), height=height)
    except Exception:
        return None


def _local(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y à %H:%M") if dt else ""


def render(version, signature=None, countersign=None):
    """version : CharterVersion ; signature : CharterSignature signée (ou None pour la version de lecture) ;
    countersign : dict(name, title, image_bytes, at) pour la contre-signature du réseau."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"{version.title}, version {version.version}", author="Urban Hub Connect")
    story = []
    if LOGO.exists():
        from PIL import Image as PILImage
        with PILImage.open(LOGO) as im:
            w, h = im.size
        logo = Image(str(LOGO), width=14 * mm * w / float(h), height=14 * mm)
        logo.hAlign = "LEFT"
        story += [logo, Spacer(1, 4 * mm)]
    story += [Paragraph(escape(version.title), S["title"])]
    if version.subtitle:
        story.append(Paragraph(escape(version.subtitle), S["sub"]))
    story.append(Paragraph(f"Version {escape(version.version)} · datée du {version.published_on:%d/%m/%Y}", S["meta"]))
    story += body_flowables(version.body)
    if version.kind == "network" and MENTION not in version.body:  # mention obligatoire, si le texte ne la contient pas
        story.append(Paragraph(f"<i>{escape(MENTION)}</i>", S["p"]))

    block = [Paragraph("Signature", S["h"]), Paragraph(_inline(version.signature_formula), S["p"])]
    if signature is None:
        block.append(Paragraph("Nom et prénom : ______________________ · Organisation et fonction : ______________________"
                               "<br/>Fait à __________, le ___/___/20___ · Signature :", S["p"]))
    else:
        rows = [["Signataire", signature.signer_name], ["Organisation", signature.signer_organization],
                ["Fonction", signature.signer_function], ["Collège", signature.signer_college],
                ["Signée le", _local(signature.signed_at)], ["Référence", signature.reference]]
        rows = [[Paragraph(f"<b>{k}</b>", S["p"]), Paragraph(escape(v or ""), S["p"])] for k, v in rows if v]
        t = Table(rows, colWidths=[35 * mm, 135 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
        block.append(t)
        img = _signature_image(signature.signature_image)
        if img:
            block += [Paragraph("Signature :", S["p"]), img]
        elif signature.signature_typed:
            block.append(Paragraph(f"Signature (nom saisi) : <b>{escape(signature.signature_typed)}</b>", S["p"]))
        block.append(Paragraph(f"Empreinte d'intégrité (SHA-256) : {signature.fingerprint}", S["small"]))
    story.append(KeepTogether(block))

    if countersign:
        cs = [Paragraph("Pour Urban Hub Connect", S["h"]),
              Paragraph(escape(" · ".join(x for x in (countersign.get("name"), countersign.get("title")) if x)), S["p"]),
              Paragraph(f"Contre-signée le {_local(countersign.get('at'))}", S["p"])]
        if countersign.get("image_bytes"):
            from PIL import Image as PILImage
            with PILImage.open(io.BytesIO(countersign["image_bytes"])) as im:
                w, h = im.size
            height = min(50 * mm * h / float(w or 1), 22 * mm)
            cs.append(Image(io.BytesIO(countersign["image_bytes"]), width=height * w / float(h or 1), height=height))
        story.append(KeepTogether(cs))
    story.append(Paragraph("Ouvrir. Connecter. Agir.", S["foot"]))
    doc.build(story)
    return buf.getvalue()
