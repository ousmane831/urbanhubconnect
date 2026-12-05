"""PDF des factures et des reçus (logo officiel, mentions légales de l'émetteur, montants en FCFA)."""
import io
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.charters.pdf import LOGO

NAVY, GREEN, GREY, LIGHT = colors.HexColor("#0E2240"), colors.HexColor("#1E5C3F"), colors.HexColor("#5B6676"), colors.HexColor("#EEF3EF")
S = {
    "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY),
    "p": ParagraphStyle("p", fontName="Helvetica", fontSize=9.5, leading=13),
    "b": ParagraphStyle("b", fontName="Helvetica-Bold", fontSize=9.5, leading=13),
    "small": ParagraphStyle("s", fontName="Helvetica", fontSize=8, leading=11, textColor=GREY),
    "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=GREEN, spaceBefore=6, spaceAfter=3),
}


def fcfa(n):
    return f"{n:,}".replace(",", " ") + " FCFA"


def _lines(text):
    return "<br/>".join(escape(line) for line in (text or "").splitlines() if line.strip())


def _header(title, number, date, issuer):
    from PIL import Image as PILImage
    left = []
    if LOGO.exists():
        with PILImage.open(LOGO) as im:
            w, h = im.size
        left.append(Image(str(LOGO), width=13 * mm * w / float(h), height=13 * mm))
    left.append(Paragraph(_lines(issuer) or "Urban Hub Connect", S["small"]))
    right = [Paragraph(escape(title), S["title"]), Paragraph(f"<b>N° {escape(number)}</b>", S["p"]),
             Paragraph(f"Date : {date:%d/%m/%Y}", S["p"])]
    t = Table([[left, right]], colWidths=[95 * mm, 79 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    return t


def _amounts(rows):
    t = Table([[Paragraph(k, S["b"] if bold else S["p"]), Paragraph(v, S["b"] if bold else S["p"])] for k, v, bold in rows],
              colWidths=[120 * mm, 54 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#C9CED6")),
                           ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def _doc(story):
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                      author="Urban Hub Connect").build(story)
    return buf.getvalue()


def invoice_pdf(inv, issuer, bank, online=False, mobile=""):
    story = [_header(inv.get_kind_display(), inv.display_number, timezone.localtime(inv.issued_at), issuer), Spacer(1, 8 * mm),
             Paragraph("Facturé à", S["h"]),
             Paragraph(f"{escape(inv.payer_name)}<br/>{escape(inv.payer_organization)}<br/>{escape(inv.payer_email)}", S["p"]),
             Spacer(1, 5 * mm)]
    rows = [("Désignation", "Montant", True), (escape(inv.object), fcfa(inv.amount_fcfa), False)]
    if inv.related_id:
        rows.append((f"Facture liée : n° {inv.related.display_number}", "", False))
    rows.append(("Total à payer", fcfa(inv.amount_fcfa), True))
    story.append(_amounts(rows))
    if inv.dossier_ref:
        story.append(Paragraph(f"Dossier : {escape(inv.dossier_ref)}", S["small"]))
    if inv.due_date:
        story.append(Paragraph(f"Échéance : {inv.due_date:%d/%m/%Y}", S["p"]))
    story += [Paragraph("Règlement", S["h"]),
              Paragraph((f"Par Wave ou Orange Money au <b>{escape(mobile)}</b>, ou par virement" if mobile else "Par virement")
                        + " avec les coordonnées ci-dessous. Après votre paiement, déclarez-le depuis votre facture en ligne : "
                        "un reçu vous est envoyé dès que la Coordination l'a confirmé.", S["p"])]
    if bank:
        story.append(Paragraph(_lines(bank), S["p"]))
    story.append(Paragraph(f"Référence à rappeler lors du paiement : facture n° {inv.display_number}", S["b"]))
    return _doc(story)


def receipt_pdf(rec, issuer):
    inv = rec.payment.invoice
    title = rec.get_kind_display()
    story = [_header(title, rec.number, timezone.localtime(rec.issued_at), issuer), Spacer(1, 8 * mm),
             Paragraph("Reçu de", S["h"]), Paragraph(f"{escape(rec.payer_name)}<br/>{escape(inv.payer_organization)}", S["p"]),
             Spacer(1, 5 * mm)]
    sign = "-" if rec.kind == rec.Kind.REFUND else ""
    rows = [("Détail", "", True), (f"Objet : {escape(inv.object)}", "", False),
            (f"Facture n° {inv.display_number}", fcfa(inv.amount_fcfa), False),
            ("Montant remboursé" if rec.kind == rec.Kind.REFUND else "Montant payé", sign + fcfa(abs(rec.amount_fcfa)), True),
            ("Reste à payer", fcfa(rec.due_after_fcfa), False),
            (f"Mode : {rec.get_method_display()}", f"Réf. {escape(rec.transaction_ref)}" if rec.transaction_ref else "", False),
            ("Date et heure", f"{timezone.localtime(rec.issued_at):%d/%m/%Y %H:%M}", False)]
    story.append(_amounts(rows))
    if rec.final:
        story.append(Paragraph("Facture soldée.", S["h"]))
    if rec.replaces_id:
        story.append(Paragraph(f"Ce reçu rectifie et remplace le reçu n° {escape(rec.replaces.number)}.", S["b"]))
    if rec.note:
        story.append(Paragraph(escape(rec.note), S["p"]))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph("Merci pour votre confiance. Ouvrir. Connecter. Agir.", S["small"]))
    return _doc(story)
