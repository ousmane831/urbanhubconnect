"""Message aux participants du Grand Week-End (ex. report de l'événement à une date ultérieure).

La Coordination rédige l'objet et le texte, s'envoie un test, puis lance l'envoi : la liste des destinataires est figée à ce
moment-là (une adresse = un seul e-mail, même si elle a plusieurs dossiers). Les e-mails partent par lots depuis l'adresse du
site (minuteur des campagnes, toutes les 15 minutes), avec suivi des envois et des échecs. Les dossiers refusés ou annulés ne
reçoivent rien.
"""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import MessageDelivery, ParticipantMessage

logger = logging.getLogger(__name__)
BATCH = 45          # par passage du minuteur (toutes les 15 minutes) : environ 180 e-mails par heure
MAX_ATTEMPTS = 3
EXCLUDED = ("rejected", "cancelled")

DEFAULT_SUBJECT = "Grand Week-End du Pôle : report à une date ultérieure"
DEFAULT_BODY = (
    "Nous vous informons que le Grand Week-End du Pôle, initialement prévu les 11 et 12 décembre 2026 à The GROUND Dakar "
    "Diamniadio, est reporté à une date ultérieure.\n\n"
    "Votre inscription et votre badge restent valables : vous n'avez aucune démarche à faire. La nouvelle date vous sera "
    "communiquée par e-mail dès qu'elle sera arrêtée.\n\n"
    "Nous vous prions de nous excuser pour ce changement et vous remercions de votre compréhension."
)


def _sources():
    from apps.events.models import (AwardApplication, BusinessConnectRegistration, EventRequest, GalaRequest, StandRequest,
                                    VolunteerApplication)
    from apps.press.models import PressAccreditation
    return [
        (EventRequest.objects.filter(kind__in=EventRequest.BADGE_KINDS), "name"),
        (BusinessConnectRegistration.objects.all(), "participant_name"),
        (StandRequest.objects.all(), "manager"),
        (PressAccreditation.objects.all(), "name"),
        (VolunteerApplication.objects.all(), "name"),
        (AwardApplication.objects.all(), "applicant_name"),
        (GalaRequest.objects.all(), "name"),
    ]


def recipients():
    """{adresse en minuscules: nom} pour tous les dossiers de l'événement non refusés ni annulés, plus les contacts des quotas
    d'invités (partenaires, délégations, exposants)."""
    from apps.events.models import GuestQuota
    found = {}
    for qs, name_field in _sources():
        for email, name in qs.exclude(status__in=EXCLUDED).order_by("created_at").values_list("email", name_field):
            key = (email or "").strip().lower()
            if key and key not in found:
                found[key] = (name or "").strip()
    for email, name in GuestQuota.objects.order_by("created_at").values_list("holder_email", "holder_name"):
        key = (email or "").strip().lower()
        if key and key not in found:
            found[key] = (name or "").strip()
    return found


def compose(msg, name=""):
    from . import dossiers
    hello = f"Bonjour {name}," if name else "Bonjour,"
    return (f"{hello}\n\n{msg.body.strip()}\n\nUrban Hub Connect\n\n--\n"
            "Ce message est envoyé à toutes les personnes inscrites au Grand Week-End du Pôle. Si vous avez besoin d'aide, "
            f"utilisez le formulaire d'assistance : {dossiers.site()}/suivi#aide")


def send_test(msg, email, name=""):
    send_mail(f"[TEST] {msg.subject}", compose(msg, name), settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)


def add_recipients(msg):
    """Fige les destinataires (au lancement) ou ajoute les adresses apparues depuis (« Compléter »). Retourne le nombre ajouté."""
    known = set(msg.deliveries.values_list("email", flat=True))
    new = [MessageDelivery(message=msg, email=e, name=n) for e, n in recipients().items() if e not in known]
    MessageDelivery.objects.bulk_create(new, ignore_conflicts=True)
    return len(new)


def start(msg):
    with transaction.atomic():
        msg = ParticipantMessage.objects.select_for_update().get(pk=msg.pk)
        if msg.status != ParticipantMessage.Status.DRAFT:
            return msg, 0
        added = add_recipients(msg)
        msg.status, msg.started_at = ParticipantMessage.Status.SENDING, timezone.now()
        msg.save(update_fields=["status", "started_at", "updated_at"])
    return msg, added


def send_batch(limit=BATCH):
    """Appelée par le minuteur : envoie le lot suivant de chaque message en cours. Retourne le nombre d'e-mails partis."""
    sent = 0
    for msg in ParticipantMessage.objects.filter(status=ParticipantMessage.Status.SENDING).order_by("started_at"):
        pending = list(msg.deliveries.filter(sent_at__isnull=True, attempts__lt=MAX_ATTEMPTS).order_by("pk")[:max(limit - sent, 0)])
        for d in pending:
            # Verrou par ligne : deux passages simultanés du minuteur n'envoient jamais deux fois à la même adresse.
            claimed = MessageDelivery.objects.filter(pk=d.pk, sent_at__isnull=True, attempts=d.attempts).update(attempts=d.attempts + 1)
            if not claimed:
                continue
            try:
                send_mail(msg.subject, compose(msg, d.name), settings.DEFAULT_FROM_EMAIL, [d.email], fail_silently=False)
            except Exception as exc:
                logger.exception("Message aux participants non envoyé (message %s)", msg.pk)
                MessageDelivery.objects.filter(pk=d.pk).update(error=str(exc)[:300])
                continue
            MessageDelivery.objects.filter(pk=d.pk).update(sent_at=timezone.now(), error="")
            sent += 1
        if not msg.deliveries.filter(sent_at__isnull=True, attempts__lt=MAX_ATTEMPTS).exists():
            msg.status, msg.finished_at = ParticipantMessage.Status.DONE, timezone.now()
            msg.save(update_fields=["status", "finished_at", "updated_at"])
        if sent >= limit:
            break
    return sent


def stats(msg):
    qs = msg.deliveries
    total = qs.count()
    sent = qs.filter(sent_at__isnull=False).count()
    failed = qs.filter(sent_at__isnull=True, attempts__gte=MAX_ATTEMPTS).count()
    return {"total": total, "sent": sent, "failed": failed, "pending": total - sent - failed}


def retry_failed(msg):
    n = msg.deliveries.filter(sent_at__isnull=True, attempts__gte=MAX_ATTEMPTS).update(attempts=0)
    if n and msg.status == ParticipantMessage.Status.DONE:
        msg.status, msg.finished_at = ParticipantMessage.Status.SENDING, None
        msg.save(update_fields=["status", "finished_at", "updated_at"])
    return n


# ---------- Liste de secours (Excel) ----------
def _cell(v):
    v = "" if v is None else str(v).strip()
    return "'" + v if v.startswith("=") else v  # jamais de formule exécutée à l'ouverture du fichier


def participants_rows():
    """Une ligne par dossier non refusé ni annulé, plus les contacts des quotas d'invités. Lue en direct à chaque téléchargement."""
    from apps.events.models import EventRequest, GuestQuota
    from . import dossiers
    rows = []
    for qs, name_field in _sources():
        for o in qs.exclude(status__in=EXCLUDED).order_by("created_at"):
            org = getattr(o, "organization", "") or getattr(o, "structure", "") or getattr(o, "media", "")
            job = getattr(o, "job_title", "") or getattr(o, "role", "")
            category = o.get_badge_category_display() if isinstance(o, EventRequest) else dossiers.kind_label(o)
            rows.append([dossiers.reference(o), dossiers.kind_label(o), getattr(o, name_field), org, job, category,
                         o.email, getattr(o, "phone", ""), o.get_status_display(), timezone.localtime(o.created_at).strftime("%d/%m/%Y %H:%M")])
    for g in GuestQuota.objects.order_by("created_at"):
        rows.append(["", "Contact d'un quota d'invités", g.holder_name, g.organization, "", g.get_kind_display(),
                     g.holder_email, "", f"{g.quota} invité(s)", timezone.localtime(g.created_at).strftime("%d/%m/%Y %H:%M")])
    return rows


HEADERS = ["Référence", "Type de dossier", "Nom", "Organisation / structure", "Fonction", "Catégorie", "E-mail", "Téléphone",
           "Statut", "Reçu le"]


def participants_xlsx():
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Inscrits"
    ws.append(HEADERS)
    for row in participants_rows():
        ws.append([_cell(v) for v in row])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0B2545")
    for col, width in zip("ABCDEFGHIJ", (12, 30, 28, 30, 22, 22, 32, 18, 18, 17)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
