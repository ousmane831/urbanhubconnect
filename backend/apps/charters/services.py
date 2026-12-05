"""Envoi automatique et signature en ligne des Chartes (cahier des charges du 5 décembre 2026).

- Envoi : une seule fois par dossier et par version, à la validation (adhésion, partenariat, stand : Charte du réseau ;
  bénévole retenu : Charte du bénévole). Lien personnel sans compte, valable 30 jours et renouvelable ; PDF de lecture joint.
- Relance : une seule, cinq jours après l'envoi, si la Charte n'est pas signée ; aucune après un refus.
- Signature : PDF signé (texte, signataire, référence, date, empreinte) envoyé au signataire et à la Coordination.
- Après signature : adhésion marquée « Charte signée » ; bénévole : badge délivré.
"""
import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.mail import EmailMessage
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import pdf
from .models import CharterSignature as Sig, CharterVersion, Kind

logger = logging.getLogger(__name__)
LINK_DAYS, REMIND_AFTER = 30, timedelta(days=5)
MAX_SIGNATURE_IMAGE = 300_000  # octets (image PNG encodée)


def site():
    return getattr(settings, "FRONTEND_URL", settings.SITE_URL).rstrip("/")


def current(kind):
    return CharterVersion.objects.filter(kind=kind, is_current=True).first()


def sign_url(sig):
    return f"{site()}/charte/{sig.token}"


def _footer():
    return (f"Ce message est automatique. Aucune réponse n'est nécessaire. Si vous avez besoin d'aide, utilisez le formulaire "
            f"d'assistance : {site()}/suivi#aide")


def _mail(to, subject, body, attachments=(), cc_coordination=False):
    msg = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [to],
                       bcc=[settings.CONTACT_RECIPIENT] if cc_coordination and getattr(settings, "CONTACT_RECIPIENT", "") else None)
    for name, data, mime in attachments:
        msg.attach(name, data, mime)
    try:
        msg.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("E-mail de Charte non envoyé (%s)", subject)
        return False


def reading_pdf(version):
    return pdf.render(version)


# ---------- Envoi ----------
def request(kind, email, name="", organization="", source="", dossier_id=None, send_now=True):
    """Demande de signature pour un dossier : créée et envoyée une seule fois par dossier et par version."""
    version = current(kind)
    if version is None or not email:
        return None
    if dossier_id is not None:
        existing = Sig.objects.filter(source=source, dossier_id=dossier_id, version=version).first()
        if existing:
            return existing
    try:
        with transaction.atomic():
            sig = Sig.objects.create(version=version, token=secrets.token_urlsafe(16), email=email.strip(), name=name[:150],
                                     organization=organization[:200], source=source, dossier_id=dossier_id)
    except IntegrityError:  # deux validations simultanées : la demande existe déjà
        return Sig.objects.filter(source=source, dossier_id=dossier_id, version=version).first()
    if send_now:
        send(sig)
    return sig


def send(sig, renew=False):
    """Envoie (ou renouvelle) le lien personnel : « Votre Charte est prête… »."""
    if renew or not sig.token:
        sig.token = secrets.token_urlsafe(16)
    sig.sent_at, sig.expires_at = timezone.now(), timezone.now() + timedelta(days=LINK_DAYS)
    sig.status = Sig.Status.SENT
    sig.save(update_fields=["token", "sent_at", "expires_at", "status"])
    hello = f"Bonjour {sig.name},\n\n" if sig.name else "Bonjour,\n\n"
    body = (f"{hello}Votre Charte est prête. Lisez-la, puis signez-la en ligne en quelques instants :\n{sign_url(sig)}\n\n"
            f"Le texte complet est aussi joint en PDF. Ce lien personnel est valable {LINK_DAYS} jours.\n\n"
            + (f"{pdf.MENTION}\n\n" if sig.version.kind == Kind.NETWORK else "")
            + f"Urban Hub Connect\n\n--\n{_footer()}")
    return _mail(sig.email, f"{sig.version.title} : à signer en ligne", body,
                 [(f"{sig.version.get_kind_display()} v{sig.version.version}.pdf", reading_pdf(sig.version), "application/pdf")])


def remind_and_expire(now=None):
    """Tâche régulière : une seule relance après 5 jours ; liens dépassés passés à « expirée »."""
    now = now or timezone.now()
    expired = Sig.objects.filter(status=Sig.Status.SENT, expires_at__lt=now).update(status=Sig.Status.EXPIRED)
    reminded = 0
    for sig in Sig.objects.filter(status=Sig.Status.SENT, reminded_at__isnull=True, sent_at__lte=now - REMIND_AFTER).select_related("version"):
        body = (f"Bonjour {sig.name or ''},\n\nPetit rappel : votre {sig.version.title} attend votre signature.\n{sign_url(sig)}\n\n"
                f"Urban Hub Connect\n\n--\n{_footer()}")
        if _mail(sig.email, f"Rappel : {sig.version.title} à signer", body):
            sig.reminded_at = now
            sig.save(update_fields=["reminded_at"])
            reminded += 1
    return reminded, expired


def renew(token):
    """Lien expiré : un nouveau lien est envoyé à l'adresse prévue (même réponse dans tous les cas)."""
    sig = Sig.objects.filter(token=token, status__in=[Sig.Status.EXPIRED, Sig.Status.SENT]).first()
    if sig and (sig.status == Sig.Status.EXPIRED or (sig.expires_at and sig.expires_at < timezone.now())):
        send(sig, renew=True)


# ---------- Signature ----------
def is_open(sig):
    return sig.status in (Sig.Status.SENT, Sig.Status.TO_SIGN) and (not sig.expires_at or sig.expires_at >= timezone.now())


def _fingerprint(sig):
    data = "\n".join([sig.version.kind, sig.version.version, sig.version.body, sig.signer_name, sig.signer_organization,
                      sig.signer_function, sig.signer_college, sig.signed_at.isoformat(), sig.email,
                      hashlib.sha256((sig.signature_image or sig.signature_typed).encode()).hexdigest()])
    return hashlib.sha256(data.encode()).hexdigest()


@transaction.atomic
def sign(sig, *, name, organization="", function="", college="", accepted=False, image="", typed=""):
    sig = Sig.objects.select_for_update().get(pk=sig.pk)
    if sig.status == Sig.Status.SIGNED:
        return sig  # double clic : rien de nouveau
    if not is_open(sig):
        raise ValidationError("Ce lien n'est plus valable. Demandez un nouveau lien.")
    errors = {}
    if not accepted:
        errors["accepted"] = "Cochez la case pour confirmer que vous avez lu la Charte."
    if not name.strip():
        errors["name"] = "Indiquez votre nom et votre prénom."
    image = image if image.startswith("data:image/png;base64,") else ""
    if len(image) > MAX_SIGNATURE_IMAGE:
        errors["signature"] = "La signature est trop lourde : effacez-la et recommencez."
    if not image and not typed.strip():
        errors["signature"] = "Tracez votre signature ou saisissez votre nom."
    if errors:
        raise ValidationError(errors)
    sig.signer_name, sig.signer_organization = name.strip()[:150], organization.strip()[:200]
    sig.signer_function, sig.signer_college = function.strip()[:150], college.strip()[:150]
    sig.signature_image, sig.signature_typed = image, ("" if image else typed.strip()[:150])
    sig.signed_at, sig.status = timezone.now(), Sig.Status.SIGNED
    sig.fingerprint = _fingerprint(sig)
    sig.save()
    content = pdf.render(sig.version, sig)
    sig.signed_pdf.save(f"charte-{sig.reference}.pdf", ContentFile(content), save=True)
    transaction.on_commit(lambda: _after_signature(sig.pk, content))
    return sig


def _after_signature(pk, content):
    sig = Sig.objects.select_related("version").get(pk=pk)
    _mail(sig.email, f"{sig.version.title} signée",
          f"Bonjour {sig.signer_name},\n\nMerci : votre Charte est signée. Le PDF signé est joint, avec la référence {sig.reference}.\n\n"
          f"Urban Hub Connect\n\n--\n{_footer()}",
          [(f"charte-signee-{sig.reference}.pdf", content, "application/pdf")], cc_coordination=True)
    on_signed(sig)


def on_signed(sig):
    """Suites d'une signature : adhésion « Charte signée » ; bénévole : badge délivré."""
    try:
        if sig.source == "membership" and sig.dossier_id:
            from apps.memberships import services as ms
            from apps.memberships.models import Membership
            m = Membership.objects.filter(pk=sig.dossier_id).first()
            if m and not m.charter_signed_on:
                ms.record_charter(m, timezone.localdate(sig.signed_at))
        elif sig.source == "volunteer" and sig.dossier_id:
            from apps.events import badges
            from apps.events.models import VolunteerApplication
            v = VolunteerApplication.objects.filter(pk=sig.dossier_id, status="accepted").first()
            if v:
                badges.staff_badge(v.name, v.email, "volunteer", organization=v.organization, source=("volunteer", v.pk))
    except Exception:
        logger.exception("Suite de signature non appliquée (%s)", sig.pk)


def refuse(sig):
    if sig.status in (Sig.Status.SENT, Sig.Status.TO_SIGN, Sig.Status.EXPIRED):
        sig.status, sig.refused_at = Sig.Status.REFUSED, timezone.now()
        sig.save(update_fields=["status", "refused_at"])
    return sig


def submit_paper(sig, upload):
    """Variante papier : la version imprimée, signée et cachetée, est déposée (photo ou PDF) puis validée par la Coordination."""
    if sig.status not in (Sig.Status.SENT, Sig.Status.TO_SIGN, Sig.Status.EXPIRED, Sig.Status.PAPER):
        raise ValidationError("Cette Charte n'attend plus de signature.")
    sig.paper_file.save(f"papier-{sig.reference}-{upload.name}"[-120:], upload, save=False)
    sig.status = Sig.Status.PAPER
    sig.save(update_fields=["paper_file", "status"])
    return sig


@transaction.atomic
def validate_paper(sig, user):
    sig = Sig.objects.select_for_update().get(pk=sig.pk)
    if sig.status != Sig.Status.PAPER:
        raise ValidationError("Aucune version papier à valider.")
    sig.status, sig.signed_at = Sig.Status.SIGNED, timezone.now()
    sig.signer_name = sig.signer_name or sig.name
    sig.signer_organization = sig.signer_organization or sig.organization
    sig.signature_typed = "Version papier signée, déposée et validée par la Coordination"
    sig.fingerprint = _fingerprint(sig)
    sig.countersigned_by = None
    sig.save()
    transaction.on_commit(lambda: on_signed(Sig.objects.get(pk=sig.pk)))
    return sig


def countersign(sig, user):
    """Contre-signature du réseau en un clic, avec la signature fournie par la Coordination ; renvoi du PDF contre-signé."""
    from apps.core.models import SiteSettings
    if sig.status != Sig.Status.SIGNED:
        raise ValidationError("Seule une Charte signée peut être contre-signée.")
    s = SiteSettings.load()
    if not s.charter_countersign_name:
        raise ValidationError("Renseignez d'abord le signataire du réseau dans les Paramètres du site (Chartes).")
    image = None
    if s.charter_countersign_image:
        with s.charter_countersign_image.open("rb") as f:
            image = f.read()
    sig.countersigned_at, sig.countersigned_by = timezone.now(), user
    content = pdf.render(sig.version, sig, {"name": s.charter_countersign_name, "title": s.charter_countersign_title,
                                            "image_bytes": image, "at": sig.countersigned_at})
    sig.signed_pdf.save(f"charte-{sig.reference}-contresignee.pdf", ContentFile(content), save=False)
    sig.save(update_fields=["countersigned_at", "countersigned_by", "signed_pdf"])
    return _mail(sig.email, f"{sig.version.title} contre-signée par Urban Hub Connect",
                 f"Bonjour {sig.signer_name},\n\nVotre Charte (référence {sig.reference}) est désormais contre-signée par le réseau. "
                 f"Le PDF contre-signé est joint.\n\nUrban Hub Connect\n\n--\n{_footer()}",
                 [(f"charte-{sig.reference}-contresignee.pdf", content, "application/pdf")])


def on_site(email, name, organization=""):
    """Signature sur place le jour du lancement (lien court ou QR code à l'accueil) : la Charte du réseau en vigueur."""
    version = current(Kind.NETWORK)
    if version is None:
        raise ValidationError("La Charte du réseau n'est pas encore publiée.")
    return Sig.objects.create(version=version, token=secrets.token_urlsafe(16), email=email.strip(), name=name.strip()[:150],
                              organization=organization.strip()[:200], source="accueil", status=Sig.Status.SENT,
                              sent_at=timezone.now(), expires_at=timezone.now() + timedelta(days=LINK_DAYS))
