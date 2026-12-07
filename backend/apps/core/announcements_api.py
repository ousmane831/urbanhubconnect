"""API « Message aux participants » de l'Espace Coordination : rédaction, test, lancement et suivi de l'envoi."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from . import announcements as svc
from .coordination_api import audit, staff_api
from .models import ParticipantMessage as Msg


def _row(m):
    return {"id": m.id, "subject": m.subject, "body": m.body, "status": m.status, "status_label": m.get_status_display(),
            "test_sent_at": m.test_sent_at, "started_at": m.started_at, "finished_at": m.finished_at,
            "created_by": m.created_by.get_full_name() or m.created_by.email if m.created_by else "",
            "stats": svc.stats(m),
            "failures": list(m.deliveries.filter(sent_at__isnull=True, attempts__gte=svc.MAX_ATTEMPTS)
                             .values("email", "error")[:50])}


def _clean(data):
    subject, body = str(data.get("subject", "")).strip(), str(data.get("body", "")).strip()
    errors = {}
    if not subject:
        errors["subject"] = ["Indiquez l'objet du message."]
    elif len(subject) > 200:
        errors["subject"] = ["200 caractères au maximum."]
    if len(body) < 20:
        errors["body"] = ["Rédigez le message (20 caractères au moins)."]
    return subject, body, errors


@staff_api(["GET", "POST"])
def board(request):
    if request.method == "POST":
        subject, body, errors = _clean(request.data)
        if errors:
            return Response(errors, status=400)
        m = Msg.objects.create(subject=subject, body=body, created_by=request.user)
        audit(request.user, m, "Message aux participants : brouillon créé")
        return Response(_row(m), status=201)
    return Response({"recipients": len(svc.recipients()), "default_subject": svc.DEFAULT_SUBJECT,
                     "default_body": svc.DEFAULT_BODY, "test_email": request.user.email,
                     "messages": [_row(m) for m in Msg.objects.select_related("created_by")[:10]]})


@staff_api(["POST"])
def action(request, pk, name):
    m = get_object_or_404(Msg, pk=pk)
    if name == "modifier":
        if m.status != Msg.Status.DRAFT:
            return Response({"detail": "Ce message est déjà envoyé : il ne peut plus être modifié."}, status=400)
        subject, body, errors = _clean(request.data)
        if errors:
            return Response(errors, status=400)
        m.subject, m.body, m.test_sent_at = subject, body, None  # un nouveau test est demandé après modification
        m.save()
        return Response(_row(m))
    if name == "test":
        if not request.user.email:
            return Response({"detail": "Votre compte n'a pas d'adresse e-mail."}, status=400)
        try:
            svc.send_test(m, request.user.email, request.user.get_full_name())
        except Exception:
            return Response({"detail": "Le test n'a pas pu être envoyé : vérifiez la configuration e-mail du serveur."}, status=502)
        m.test_sent_at = timezone.now()
        m.save(update_fields=["test_sent_at", "updated_at"])
        return Response({**_row(m), "detail": f"Test envoyé à {request.user.email}."})
    if name == "envoyer":
        if m.status != Msg.Status.DRAFT:
            return Response({"detail": "Ce message est déjà lancé."}, status=400)
        if not m.test_sent_at:
            return Response({"detail": "Envoyez-vous d'abord un test et relisez-le."}, status=400)
        m, added = svc.start(m)
        audit(request.user, m, f"Message aux participants : envoi lancé ({added} destinataires)")
        return Response({**_row(m), "detail": f"Envoi lancé : {added} destinataire(s). Les e-mails partent par lots, toutes les 15 minutes."})
    if name == "completer":
        if m.status == Msg.Status.DRAFT:
            return Response({"detail": "Lancez d'abord l'envoi."}, status=400)
        added = svc.add_recipients(m)
        if added and m.status == Msg.Status.DONE:
            m.status, m.finished_at = Msg.Status.SENDING, None
            m.save(update_fields=["status", "finished_at", "updated_at"])
        audit(request.user, m, f"Message aux participants : {added} nouveau(x) destinataire(s)")
        return Response({**_row(m), "detail": f"{added} nouvelle(s) adresse(s) ajoutée(s)." if added else "Aucune nouvelle adresse."})
    if name == "relancer":
        n = svc.retry_failed(m)
        return Response({**_row(m), "detail": f"{n} envoi(s) en échec remis dans la file."})
    if name == "supprimer":
        if m.status != Msg.Status.DRAFT:
            return Response({"detail": "Un message lancé est conservé pour le suivi."}, status=400)
        m.delete()
        return Response({"detail": "Brouillon supprimé."})
    return Response({"detail": "Action inconnue."}, status=404)


@staff_api(["GET"])
def export_xlsx(request):
    """Liste de secours des inscrits (données personnelles : à conserver par la Coordination)."""
    from django.http import HttpResponse
    from .models import SiteSettings
    audit(request.user, SiteSettings.load(), "Téléchargement de la liste des inscrits (Excel)")
    response = HttpResponse(svc.participants_xlsx(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    stamp = timezone.localtime().strftime("%Y-%m-%d-%Hh%M")
    response["Content-Disposition"] = f'attachment; filename="inscrits-grand-week-end-{stamp}.xlsx"'
    response["Cache-Control"] = "no-store"
    return response
