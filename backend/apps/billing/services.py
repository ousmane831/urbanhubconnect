"""Factures, paiements et reçus (cahier des charges du 5 décembre 2026, lot 2 : paiements manuels).

- Facture : numéro de la série en cours (sans trou ni doublon), PDF, e-mail « Votre facture n° … est disponible ».
- Paiement manuel (virement, chèque, espèces, Orange Money ou Wave reçu hors site) : saisi par la Coordination ou la Finance
  avec sa pièce justificative ; un reçu numéroté REC-2026-0001… part aussitôt au payeur.
- Un reçu par paiement ; reçu final « facture soldée » ; jamais modifié (reçu rectificatif lié) ; remboursement : reçu de
  remboursement lié, après décision écrite.
- Adhésion liée (référence UHC-…) : le paiement est aussi reporté sur la cotisation.
"""
import csv
import io
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from . import pdf
from .models import Invoice, Log, Method, Payment, Receipt, Sequence

logger = logging.getLogger(__name__)


def site():
    return getattr(settings, "FRONTEND_URL", settings.SITE_URL).rstrip("/")


def _settings():
    from apps.core.models import SiteSettings
    return SiteSettings.load()


def log(user, action, detail=""):
    Log.objects.create(user=user if user and user.is_authenticated else None, action=action, detail=detail[:255])


def next_number(name):
    """Numéro suivant d'une série, sous verrou : jamais de trou ni de doublon."""
    seq, _ = Sequence.objects.select_for_update().get_or_create(name=name)
    seq.last += 1
    seq.save(update_fields=["last"])
    return seq.last


# Moyens acceptés par la Coordination : virement, Wave et Orange Money (au numéro des Paramètres du site)
ACCEPTED_METHODS = (Method.WAVE, Method.ORANGE, Method.TRANSFER)


def how_to_pay(s, inv):
    """Texte « comment payer » commun à l'e-mail, au PDF et à la page de la facture."""
    return (f"Par Wave ou Orange Money au {s.billing_mobile_number}, en indiquant la référence « facture n° {inv.display_number} », "
            "ou par virement avec les coordonnées bancaires de la facture.")


def pay_url(inv):
    return f"{site()}/facture/{inv.token}"


def _footer():
    return (f"Ce message est automatique. Aucune réponse n'est nécessaire. Pour retrouver vos factures et reçus, utilisez le lien "
            f"ci-dessus. Si vous avez besoin d'aide, utilisez le formulaire d'assistance : {site()}/suivi#aide")


def _mail(to, subject, body, attachments=()):
    msg = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
    for name, data, mime in attachments:
        msg.attach(name, data, mime)
    try:
        msg.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("E-mail de facturation non envoyé (%s)", subject)
        return False


# ---------- Factures ----------
@transaction.atomic
def create_invoice(*, payer_name, payer_email, object, amount_fcfa, payer_organization="", kind=Invoice.Kind.INVOICE,
                   dossier_ref="", due_date=None, related=None, user=None, send=True):
    if amount_fcfa <= 0:
        raise ValidationError("Le montant doit être supérieur à zéro.")
    if not payer_name.strip() or not payer_email.strip() or not object.strip():
        raise ValidationError("Indiquez le payeur, son e-mail et l'objet de la facture.")
    if kind not in Invoice.Kind.values:
        raise ValidationError("Type de facture inconnu.")
    inv = Invoice.objects.create(number=next_number("invoice"), kind=kind, token=secrets.token_urlsafe(16),
                                 dossier_ref=dossier_ref.strip()[:30], payer_name=payer_name.strip()[:200],
                                 payer_organization=payer_organization.strip()[:200], payer_email=payer_email.strip(),
                                 object=object.strip()[:255], amount_fcfa=amount_fcfa, due_date=due_date, related=related, issued_by=user)
    s = _settings()
    inv.pdf.save(f"facture-{inv.display_number}.pdf", ContentFile(pdf.invoice_pdf(inv, s.billing_issuer, s.billing_bank_details, s.online_payment_enabled, s.billing_mobile_number)), save=True)
    log(user, "Facture émise", f"n° {inv.display_number} · {inv.amount_fcfa} FCFA · {inv.payer_name}")
    if send:
        transaction.on_commit(lambda: send_invoice(inv))
    return inv


def send_invoice(inv):
    """« Votre facture n° … de … FCFA est disponible… » ; bouton « Payer » seulement si le paiement en ligne est activé."""
    s = _settings()
    amount = pdf.fcfa(inv.due_fcfa() or inv.amount_fcfa)
    body = (f"Bonjour {inv.payer_name},\n\nVotre facture n° {inv.display_number} de {amount} est disponible.\n"
            f"Vous pouvez la régler par Wave ou par Orange Money au {s.billing_mobile_number} (référence : facture n° {inv.display_number}), "
            "ou par virement avec les coordonnées jointes.\n\n"
            f"Après votre paiement, déclarez-le en un clic sur votre facture en ligne : {pay_url(inv)}\n"
            "Votre reçu vous est envoyé dès que la Coordination l'a confirmé.\n\n"
            f"Objet : {inv.object}\n\nUrban Hub Connect\n\n--\n{_footer()}")
    ok = _mail(inv.payer_email, f"Votre facture n° {inv.display_number}", body,
               [(f"facture-{inv.display_number}.pdf", inv.pdf.open("rb").read(), "application/pdf")])
    if ok:
        inv.sent_at = timezone.now()
        inv.save(update_fields=["sent_at"])
    return ok


def refresh_status(inv):
    paid = inv.paid_fcfa()
    refunded = inv.payments.filter(status=Payment.Status.REFUNDED).exists()
    if inv.status == Invoice.Status.CANCELLED:
        return inv
    if paid >= inv.amount_fcfa:
        inv.status = Invoice.Status.PAID
    elif paid > 0:
        inv.status = Invoice.Status.PARTIAL
    elif refunded:
        inv.status = Invoice.Status.REFUNDED
    elif inv.payments.filter(status__in=[Payment.Status.IN_PROGRESS, Payment.Status.TO_CHECK]).exists():
        inv.status = Invoice.Status.IN_PROGRESS
    else:
        inv.status = Invoice.Status.ISSUED
    inv.save(update_fields=["status"])
    return inv


@transaction.atomic
def cancel_invoice(inv, user, reason):
    if inv.payments.filter(status=Payment.Status.CONFIRMED).exists():
        raise ValidationError("Cette facture a des paiements confirmés : remboursez-les d'abord (reçu de remboursement).")
    inv.status = Invoice.Status.CANCELLED
    inv.save(update_fields=["status"])
    log(user, "Facture annulée", f"n° {inv.display_number} · {reason}"[:255])
    return inv


# ---------- Paiements et reçus ----------
def _issue_receipt(payment, kind=Receipt.Kind.RECEIPT, amount=None, replaces=None, note=""):
    inv = payment.invoice
    year = timezone.localdate().year
    number = f"REC-{year}-{next_number(f'receipt-{year}'):04d}"
    due_after = inv.due_fcfa()
    rec = Receipt.objects.create(number=number, kind=kind, payment=payment, amount_fcfa=payment.amount_fcfa if amount is None else amount,
                                 due_after_fcfa=due_after, final=(kind == Receipt.Kind.RECEIPT and due_after == 0),
                                 replaces=replaces, payer_name=inv.payer_name, method=payment.method,
                                 transaction_ref=payment.transaction_ref, note=note[:255])
    rec.pdf.save(f"{rec.number}.pdf", ContentFile(pdf.receipt_pdf(rec, _settings().billing_issuer)), save=True)
    transaction.on_commit(lambda: send_receipt(rec))
    return rec


def send_receipt(rec):
    inv = rec.payment.invoice
    if rec.kind == Receipt.Kind.REFUND:
        text = (f"Nous vous confirmons le remboursement de {pdf.fcfa(abs(rec.amount_fcfa))} pour la facture n° {inv.display_number}. "
                f"Votre reçu de remboursement n° {rec.number} est joint.")
    elif rec.kind == Receipt.Kind.RECTIFICATION:
        text = f"Votre reçu rectificatif n° {rec.number}, qui remplace le reçu n° {rec.replaces.number}, est joint."
    else:
        text = (f"Nous avons bien reçu votre paiement de {pdf.fcfa(rec.amount_fcfa)} pour la facture n° {inv.display_number}. "
                f"Votre reçu n° {rec.number} est joint. Merci pour votre confiance."
                + (" Votre facture est soldée." if rec.final else f" Reste à payer : {pdf.fcfa(rec.due_after_fcfa)}."))
    ok = _mail(inv.payer_email, "Votre paiement est bien reçu" if rec.kind == Receipt.Kind.RECEIPT else rec.get_kind_display(),
               f"Bonjour {inv.payer_name},\n\n{text}\n\nVos factures et reçus : {pay_url(inv)}\n\nUrban Hub Connect\n\n--\n{_footer()}",
               [(f"{rec.number}.pdf", rec.pdf.open("rb").read(), "application/pdf")])
    if ok:
        rec.sent_at = timezone.now()
        rec.save(update_fields=["sent_at"])
    return ok


@transaction.atomic
def record_payment(inv, *, amount_fcfa, method, transaction_ref="", paid_on=None, proof=None, user=None, note=""):
    """Paiement saisi à la main avec sa pièce justificative : confirmé, reçu émis et envoyé."""
    inv = Invoice.objects.select_for_update().get(pk=inv.pk)
    if inv.status in (Invoice.Status.CANCELLED, Invoice.Status.PAID):
        raise ValidationError("Cette facture est déjà soldée ou annulée.")
    if method not in ACCEPTED_METHODS:
        raise ValidationError("Modes acceptés : Wave, Orange Money ou virement.")
    if amount_fcfa <= 0:
        raise ValidationError("Le montant doit être supérieur à zéro.")
    if amount_fcfa > inv.due_fcfa():
        raise ValidationError(f"Le montant dépasse le reste à payer ({pdf.fcfa(inv.due_fcfa())}).")
    if not (transaction_ref.strip() or proof):
        raise ValidationError("Indiquez la référence de la transaction ou joignez la pièce justificative.")
    payment = Payment.objects.create(invoice=inv, amount_fcfa=amount_fcfa, method=method, status=Payment.Status.CONFIRMED,
                                     transaction_ref=transaction_ref.strip()[:100], paid_on=paid_on or timezone.localdate(),
                                     recorded_by=user, note=note[:255])
    if proof:
        payment.proof.save(f"justificatif-{inv.display_number}-{payment.pk}-{proof.name}"[-120:], proof, save=True)
    refresh_status(inv)
    rec = _issue_receipt(payment)
    log(user, "Paiement enregistré", f"facture n° {inv.display_number} · {amount_fcfa} FCFA · {payment.get_method_display()} · {rec.number}")
    _report_to_membership(inv, payment, user)
    return payment, rec


def _report_to_membership(inv, payment, user):
    """Facture d'une adhésion (référence UHC-…) : le paiement compte aussi pour la cotisation."""
    if not inv.dossier_ref.upper().startswith("UHC-"):
        return
    from apps.memberships import services as ms
    from apps.memberships.models import Membership
    m = Membership.objects.filter(reference__iexact=inv.dossier_ref).first()
    if m is None:
        return
    try:
        ms.record_payment(m, amount=payment.amount_fcfa, method=payment.method, reference=payment.transaction_ref,
                          paid_on=payment.paid_on, user=user, notes=f"Facture n° {inv.display_number}")
    except Exception:
        logger.exception("Paiement non reporté sur l'adhésion %s", m.pk)


# ---------- Paiement déclaré par le payeur (Wave, Orange Money ou virement), vérifié par la Coordination ----------
@transaction.atomic
def declare_payment(inv, *, amount_fcfa, method, transaction_ref, proof=None):
    """« J'ai payé » : le paiement est enregistré « à vérifier » (aucun reçu tant qu'il n'est pas confirmé)."""
    inv = Invoice.objects.select_for_update().get(pk=inv.pk)
    if inv.status in (Invoice.Status.CANCELLED, Invoice.Status.PAID, Invoice.Status.REFUNDED):
        raise ValidationError("Cette facture n'attend plus de paiement.")
    if method not in ACCEPTED_METHODS:
        raise ValidationError("Choisissez Wave, Orange Money ou virement.")
    pending = sum(p.amount_fcfa for p in inv.payments.filter(status=Payment.Status.TO_CHECK))
    if amount_fcfa <= 0 or amount_fcfa > inv.due_fcfa() - pending:
        raise ValidationError(f"Le montant doit être compris entre 1 et {pdf.fcfa(max(0, inv.due_fcfa() - pending))}.")
    ref = transaction_ref.strip()[:100]
    if not ref:
        raise ValidationError("Indiquez la référence de la transaction (reçue par SMS ou dans l'application).")
    if inv.payments.filter(transaction_ref__iexact=ref).exclude(status=Payment.Status.FAILED).exists():
        raise ValidationError("Ce paiement est déjà déclaré : il est en cours de vérification.")
    payment = Payment.objects.create(invoice=inv, amount_fcfa=amount_fcfa, method=method, status=Payment.Status.TO_CHECK,
                                     transaction_ref=ref, note="Déclaré par le payeur")
    if proof:
        payment.proof.save(f"capture-{inv.display_number}-{payment.pk}-{proof.name}"[-120:], proof, save=True)
    refresh_status(inv)
    log(None, "Paiement déclaré par le payeur", f"facture n° {inv.display_number} · {amount_fcfa} FCFA · {payment.get_method_display()} · {ref}")
    transaction.on_commit(lambda: _mail(
        settings.CONTACT_RECIPIENT, f"[Facturation] Paiement à vérifier · facture n° {inv.display_number}",
        f"{inv.payer_name} déclare avoir payé {pdf.fcfa(amount_fcfa)} par {payment.get_method_display()} "
        f"(référence {ref}) pour la facture n° {inv.display_number}.\n\nVérifiez la réception, puis confirmez ou rejetez le paiement "
        "dans l'Espace Coordination, onglet Facturation."))
    return payment


@transaction.atomic
def confirm_declared(payment, user):
    """La Coordination a vérifié la réception : paiement confirmé, reçu émis et envoyé."""
    payment = Payment.objects.select_for_update().select_related("invoice").get(pk=payment.pk)
    if payment.status != Payment.Status.TO_CHECK:
        raise ValidationError("Ce paiement n'est pas en attente de vérification.")
    if payment.amount_fcfa > payment.invoice.due_fcfa():
        raise ValidationError("Le montant dépasse le reste à payer : rejetez ce paiement et enregistrez le bon montant.")
    payment.status, payment.recorded_by = Payment.Status.CONFIRMED, user
    payment.save(update_fields=["status", "recorded_by"])
    refresh_status(payment.invoice)
    rec = _issue_receipt(payment)
    log(user, "Paiement déclaré confirmé", f"facture n° {payment.invoice.display_number} · {payment.amount_fcfa} FCFA · {rec.number}")
    _report_to_membership(payment.invoice, payment, user)
    return rec


@transaction.atomic
def reject_declared(payment, user, reason=""):
    """Paiement introuvable ou inexact : « Votre paiement n'a pas pu être confirmé… » (aucun reçu)."""
    payment = Payment.objects.select_for_update().select_related("invoice").get(pk=payment.pk)
    if payment.status != Payment.Status.TO_CHECK:
        raise ValidationError("Ce paiement n'est pas en attente de vérification.")
    payment.status, payment.recorded_by = Payment.Status.FAILED, user
    payment.note = (f"Rejeté : {reason}" if reason else "Rejeté")[:255]
    payment.save(update_fields=["status", "recorded_by", "note"])
    inv = refresh_status(payment.invoice)
    log(user, "Paiement déclaré rejeté", f"facture n° {inv.display_number} · {payment.amount_fcfa} FCFA · {reason}"[:255])
    transaction.on_commit(lambda: _mail(
        inv.payer_email, "Votre paiement n'a pas pu être confirmé",
        f"Bonjour {inv.payer_name},\n\nVotre paiement n'a pas pu être confirmé. Aucune somme n'est due tant que le paiement n'est pas "
        f"confirmé. Vous pouvez réessayer depuis votre facture : {pay_url(inv)}\n"
        + (f"\nMotif : {reason}\n" if reason else "")
        + f"\nRéférence : facture n° {inv.display_number} · transaction {payment.transaction_ref}\n\nUrban Hub Connect\n\n--\n{_footer()}"))
    return payment


@transaction.atomic
def refund(payment, user, reason):
    """Remboursement après décision écrite de la Coordination : reçu de remboursement lié au paiement d'origine."""
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status != Payment.Status.CONFIRMED:
        raise ValidationError("Seul un paiement confirmé peut être remboursé.")
    if not reason.strip():
        raise ValidationError("Indiquez la décision de remboursement (référence ou motif).")
    payment.status = Payment.Status.REFUNDED
    payment.save(update_fields=["status"])
    refresh_status(payment.invoice)
    rec = _issue_receipt(payment, Receipt.Kind.REFUND, amount=-payment.amount_fcfa, note=f"Remboursement : {reason}")
    log(user, "Remboursement", f"facture n° {payment.invoice.display_number} · {payment.amount_fcfa} FCFA · {rec.number}")
    return rec


@transaction.atomic
def rectify(receipt, user, *, method=None, transaction_ref=None, payer_name=None, reason=""):
    """Erreur sur un reçu : le reçu n'est pas modifié ; un reçu rectificatif lié est émis."""
    if receipt.kind != Receipt.Kind.RECEIPT:
        raise ValidationError("Seul un reçu de paiement peut être rectifié.")
    if not reason.strip():
        raise ValidationError("Indiquez la nature de l'erreur corrigée.")
    payment = receipt.payment
    if method:
        if method not in Method.values:
            raise ValidationError("Mode de paiement inconnu.")
        payment.method = method
    if transaction_ref is not None:
        payment.transaction_ref = transaction_ref.strip()[:100]
    payment.save(update_fields=["method", "transaction_ref"])
    rec = _issue_receipt(payment, Receipt.Kind.RECTIFICATION, amount=receipt.amount_fcfa, replaces=receipt, note=f"Correction : {reason}")
    if payer_name:
        rec.payer_name = payer_name.strip()[:200]
        rec.save(update_fields=["payer_name"])
        rec.pdf.save(f"{rec.number}.pdf", ContentFile(pdf.receipt_pdf(rec, _settings().billing_issuer)), save=True)
    log(user, "Reçu rectificatif", f"{rec.number} remplace {receipt.number}")
    return rec


# ---------- Suivi ----------
def overview():
    today = timezone.localdate()
    open_qs = Invoice.objects.exclude(status__in=[Invoice.Status.PAID, Invoice.Status.CANCELLED, Invoice.Status.REFUNDED])
    return {
        "paid_today": sum(p.amount_fcfa for p in Payment.objects.filter(status=Payment.Status.CONFIRMED, created_at__date=today)),
        "unpaid_count": open_qs.count(),
        "unpaid_fcfa": sum(i.due_fcfa() for i in open_qs),
        "due_soon": open_qs.filter(due_date__isnull=False, due_date__lte=today + timedelta(days=7)).count(),
        "to_check": Payment.objects.filter(status=Payment.Status.TO_CHECK).count(),
        "last_invoice": Sequence.objects.filter(name="invoice").values_list("last", flat=True).first() or 0,
    }


def export_csv():
    """Export comptable : date, facture, reçu, montant, mode, référence de transaction (UTF-8 avec BOM, pour Excel)."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Date", "Facture", "Reçu", "Type", "Montant (FCFA)", "Mode", "Référence de transaction", "Payeur", "Objet", "Dossier"])
    for r in Receipt.objects.select_related("payment__invoice").order_by("issued_at"):
        inv = r.payment.invoice
        w.writerow([timezone.localtime(r.issued_at).strftime("%d/%m/%Y %H:%M"), inv.display_number, r.number, r.get_kind_display(),
                    r.amount_fcfa, r.get_method_display(), r.transaction_ref, r.payer_name, inv.object, inv.dossier_ref])
    return "﻿" + out.getvalue()


def send_daily_recap(today=None):
    """Récapitulatif quotidien à la Coordination : paiements reçus, factures impayées, paiements à vérifier."""
    s = _settings()
    today = today or timezone.localdate()
    if s.billing_recap_sent_on == today or not Invoice.objects.exists():
        return False
    since = timezone.now() - timedelta(days=1)
    received = Payment.objects.filter(status=Payment.Status.CONFIRMED, created_at__gte=since).select_related("invoice")
    unpaid = Invoice.objects.exclude(status__in=[Invoice.Status.PAID, Invoice.Status.CANCELLED, Invoice.Status.REFUNDED])
    to_check = Payment.objects.filter(status=Payment.Status.TO_CHECK).select_related("invoice")
    lines = ["Paiements reçus (24 h) :"] + ([f"- facture n° {p.invoice.display_number} · {pdf.fcfa(p.amount_fcfa)} · {p.get_method_display()} · {p.invoice.payer_name}"
                                            for p in received] or ["- aucun"])
    lines += ["", "Factures impayées :"] + ([f"- n° {i.display_number} · reste {pdf.fcfa(i.due_fcfa())} · {i.payer_name}"
                                              + (f" · échéance {i.due_date:%d/%m/%Y}" if i.due_date else "") for i in unpaid[:100]] or ["- aucune"])
    lines += ["", "Paiements à vérifier :"] + ([f"- facture n° {p.invoice.display_number} · {pdf.fcfa(p.amount_fcfa)}" for p in to_check] or ["- aucun"])
    ok = _mail(settings.CONTACT_RECIPIENT, f"Facturation : récapitulatif du {today:%d/%m/%Y}", "\n".join(lines))
    if ok:
        s.billing_recap_sent_on = today
        s.save(update_fields=["billing_recap_sent_on"])
    return ok
