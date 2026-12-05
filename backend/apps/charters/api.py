"""API des Chartes : page de signature (lien personnel), signature sur place, et suivi par la Coordination."""
import io

import segno
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.core.coordination_api import audit, staff_api
from apps.core.validators import validate_upload_size
from . import services
from .models import MENTION, CharterSignature as Sig, Kind

PAPER_TYPES = ("application/pdf", "image/jpeg", "image/png")


class FormThrottle(ScopedRateThrottle):
    scope = "form"


def public(methods, throttled=True):
    def decorator(fn):
        if throttled:
            fn = throttle_classes([FormThrottle])(fn)
        fn = permission_classes([AllowAny])(fn)
        fn = authentication_classes([])(fn)
        return api_view(methods)(fn)
    return decorator


def _sig(token):
    sig = Sig.objects.select_related("version").filter(token=token).first()
    if sig is None:
        raise Http404
    return sig


def _expired(sig):
    return sig.status == Sig.Status.EXPIRED or (sig.status == Sig.Status.SENT and sig.expires_at and sig.expires_at < timezone.now())


def _public_state(sig):
    v = sig.version
    return {"title": v.title, "subtitle": v.subtitle, "version": v.version, "published_on": v.published_on.isoformat(),
            "kind": v.kind, "body": v.body, "formula": v.signature_formula, "mention": MENTION if v.kind == Kind.NETWORK else "",
            "status": "expired" if _expired(sig) else sig.status, "status_label": sig.get_status_display(),
            "reference": sig.reference, "name": sig.signer_name or sig.name, "organization": sig.signer_organization or sig.organization,
            "signed_at": sig.signed_at.isoformat() if sig.signed_at else None, "countersigned": bool(sig.countersigned_at)}


# ---------- public ----------
@public(["GET"], throttled=False)
def detail(request, token):
    return Response(_public_state(_sig(token)))


@public(["GET"], throttled=False)
def reading_pdf(request, token):
    sig = _sig(token)
    response = HttpResponse(services.reading_pdf(sig.version), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="charte-v{sig.version.version}.pdf"'
    return response


@public(["GET"], throttled=False)
def signed_pdf(request, token):
    sig = _sig(token)
    if sig.status != Sig.Status.SIGNED or not sig.signed_pdf:
        raise Http404
    response = HttpResponse(sig.signed_pdf.open("rb").read(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="charte-signee-{sig.reference}.pdf"'
    return response


@public(["POST"])
def sign(request, token):
    sig = _sig(token)
    d = request.data
    try:
        sig = services.sign(sig, name=str(d.get("name", "")), organization=str(d.get("organization", "")),
                            function=str(d.get("function", "")), college=str(d.get("college", "")),
                            accepted=str(d.get("accepted", "")).lower() in ("true", "1", "on"),
                            image=str(d.get("signature_image", "")), typed=str(d.get("signature_typed", "")))
    except ValidationError as e:
        return Response(e.message_dict if hasattr(e, "error_dict") else {"detail": " ".join(e.messages)}, status=400)
    return Response({"detail": f"Merci : votre Charte est signée. Le PDF signé vous est envoyé par e-mail (référence {sig.reference}).",
                     **_public_state(sig)})


@public(["POST"])
def refuse(request, token):
    sig = services.refuse(_sig(token))
    return Response({"detail": "C'est noté : vous ne recevrez pas de relance pour cette Charte.", **_public_state(sig)})


@public(["POST"])
def paper(request, token):
    sig = _sig(token)
    upload = request.FILES.get("file")
    if upload is None or upload.content_type not in PAPER_TYPES:
        return Response({"file": ["Déposez la Charte signée en PDF, JPG ou PNG."]}, status=400)
    try:
        validate_upload_size(upload)
        sig = services.submit_paper(sig, upload)
    except ValidationError as e:
        return Response({"file": e.messages}, status=400)
    return Response({"detail": "Merci : votre Charte signée est déposée. La Coordination la valide puis vous confirme sa réception.",
                     **_public_state(sig)})


@public(["POST"])
def renew(request, token):
    services.renew(token)
    return Response({"detail": "Si ce lien correspond à une Charte en attente, un nouveau lien vient d'être envoyé à l'adresse prévue."})


@public(["POST"])
def on_site(request):
    """Lancement du 11 décembre : signature sur place depuis un téléphone (lien court ou QR code affiché à l'accueil)."""
    try:
        email = serializers.EmailField().run_validation(str(request.data.get("email", "")).strip())
    except serializers.ValidationError:
        return Response({"email": ["Saisissez une adresse e-mail valide : le PDF signé y sera envoyé."]}, status=400)
    name = str(request.data.get("name", "")).strip()
    if not name:
        return Response({"name": ["Indiquez votre nom et votre prénom."]}, status=400)
    try:
        sig = services.on_site(email, name, str(request.data.get("organization", "")))
    except ValidationError as e:
        return Response({"detail": " ".join(e.messages)}, status=400)
    return Response({"token": sig.token})


@public(["GET"], throttled=False)
def on_site_qr(request):
    """QR code de la page de signature sur place, à afficher ou imprimer à l'accueil."""
    buf = io.BytesIO()
    segno.make(f"{services.site()}/charte", error="m").save(buf, kind="png", scale=14, border=3, dark="#0E2240")
    return HttpResponse(buf.getvalue(), content_type="image/png")


# ---------- Coordination ----------
def _row(sig):
    return {"id": sig.pk, "reference": sig.reference, "charter": str(sig.version), "kind": sig.version.kind,
            "name": sig.signer_name or sig.name, "organization": sig.signer_organization or sig.organization, "email": sig.email,
            "source": sig.source, "status": sig.status, "status_label": "Expirée" if _expired(sig) else sig.get_status_display(),
            "sent_at": sig.sent_at.isoformat() if sig.sent_at else None, "signed_at": sig.signed_at.isoformat() if sig.signed_at else None,
            "reminded": bool(sig.reminded_at), "countersigned": bool(sig.countersigned_at), "has_pdf": bool(sig.signed_pdf),
            "has_paper": bool(sig.paper_file)}


@staff_api(["GET", "POST"])
def board(request):
    if request.method == "POST":  # envoi manuel (ex. membre fondateur sans dossier en ligne)
        kind = str(request.data.get("kind", Kind.NETWORK))
        email = str(request.data.get("email", "")).strip()
        if kind not in Kind.values or not email:
            return Response({"detail": "Choisissez la Charte et indiquez l'adresse e-mail."}, status=400)
        sig = services.request(kind, email, str(request.data.get("name", "")), str(request.data.get("organization", "")), source="manuel")
        if sig is None:
            return Response({"detail": "Aucune version en vigueur pour cette Charte."}, status=400)
        audit(request.user, sig, "Chartes : envoi manuel")
        return Response({"detail": f"Charte envoyée à {email}."})
    qs = Sig.objects.select_related("version")
    status = request.query_params.get("etat", "")
    if status:
        qs = qs.filter(status=status)
    rows = [_row(s) for s in qs[:300]]
    counts = {s: Sig.objects.filter(status=s).count() for s in Sig.Status.values}
    return Response({"rows": rows, "counts": counts, "sign_url": f"{services.site()}/charte"})


@staff_api(["POST"])
def action(request, pk, name):
    sig = Sig.objects.select_related("version").filter(pk=pk).first()
    if sig is None:
        return Response({"detail": "Charte introuvable."}, status=404)
    try:
        if name == "countersign":
            services.countersign(sig, request.user)
            msg = "Charte contre-signée : le PDF contre-signé est envoyé au signataire."
        elif name == "validate_paper":
            services.validate_paper(sig, request.user)
            msg = "Version papier validée : la Charte est signée."
        elif name == "resend":
            if sig.status in (Sig.Status.SIGNED, Sig.Status.REFUSED):
                return Response({"detail": "Cette Charte n'attend plus de signature."}, status=400)
            services.send(sig, renew=True)
            msg = f"Nouveau lien envoyé à {sig.email}."
        else:
            return Response({"detail": "Action inconnue."}, status=400)
    except ValidationError as e:
        return Response({"detail": " ".join(e.messages)}, status=400)
    audit(request.user, sig, f"Chartes : {name}")
    return Response({"detail": msg})


@staff_api(["GET"])
def file(request, pk, which):
    sig = Sig.objects.filter(pk=pk).first()
    f = getattr(sig, "signed_pdf" if which == "pdf" else "paper_file", None) if sig else None
    if not f:
        raise Http404
    name = f.name.rsplit("/", 1)[-1]
    response = HttpResponse(f.open("rb").read(), content_type="application/pdf" if name.endswith(".pdf") else "image/jpeg")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
