"""API de facturation : espace Finance / Coordination et page publique de la facture (lien personnel)."""
from datetime import date

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.core.coordination_api import is_coordination
from apps.users.models import User
from . import services
from .models import Invoice, Log, Method, Payment, Receipt
from .pdf import fcfa

PROOF_TYPES = ("application/pdf", "image/jpeg", "image/png")


def is_finance(user):
    """Factures, paiements, reçus et exports : Coordination ou rôle Finance."""
    return is_coordination(user) or bool(user and user.is_authenticated and user.is_active and user.role == User.Role.FINANCE)


def can_read_log(user):
    """Journal des opérations sensibles : rôle Finance (et administrateur technique)."""
    return bool(user and user.is_authenticated and (user.is_superuser or user.role == User.Role.FINANCE))


class IsFinance(BasePermission):
    def has_permission(self, request, view):
        return is_finance(request.user)


def finance_api(methods):
    def decorator(fn):
        fn = permission_classes([IsFinance])(fn)
        fn = authentication_classes([SessionAuthentication])(fn)
        return api_view(methods)(fn)
    return decorator


def _error(e):
    return Response({"detail": " ".join(e.messages)}, status=400)


def _receipt(r):
    return {"id": r.pk, "number": r.number, "kind": r.get_kind_display(), "amount_fcfa": r.amount_fcfa, "final": r.final,
            "issued_at": r.issued_at.isoformat(), "sent": bool(r.sent_at), "method": r.get_method_display(),
            "replaces": r.replaces.number if r.replaces_id else ""}


def _invoice(i, detail=False):
    data = {"id": i.pk, "number": i.display_number, "kind": i.get_kind_display(), "status": i.status, "status_label": i.get_status_display(),
            "payer_name": i.payer_name, "payer_organization": i.payer_organization, "payer_email": i.payer_email, "object": i.object,
            "amount_fcfa": i.amount_fcfa, "paid_fcfa": i.paid_fcfa(), "due_fcfa": i.due_fcfa(), "dossier_ref": i.dossier_ref,
            "due_date": i.due_date.isoformat() if i.due_date else None, "issued_at": i.issued_at.isoformat(), "sent": bool(i.sent_at)}
    if detail:
        data["payments"] = [{"id": p.pk, "amount_fcfa": p.amount_fcfa, "method": p.get_method_display(), "status": p.status,
                             "status_label": p.get_status_display(), "transaction_ref": p.transaction_ref, "paid_on": p.paid_on.isoformat(),
                             "has_proof": bool(p.proof), "receipts": [_receipt(r) for r in p.receipts.all()]}
                            for p in i.payments.prefetch_related("receipts").order_by("created_at")]
    return data


def _file(f, name, content_type="application/pdf"):
    if not f:
        raise Http404
    response = HttpResponse(f.open("rb").read(), content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


# ---------- Finance / Coordination ----------
@finance_api(["GET", "POST"])
def board(request):
    if request.method == "POST":
        d = request.data
        try:
            related = Invoice.objects.filter(pk=d.get("related") or 0).first()
            inv = services.create_invoice(
                payer_name=str(d.get("payer_name", "")), payer_email=str(d.get("payer_email", "")), object=str(d.get("object", "")),
                amount_fcfa=int(str(d.get("amount_fcfa", "0")).replace(" ", "") or 0), payer_organization=str(d.get("payer_organization", "")),
                kind=str(d.get("kind", Invoice.Kind.INVOICE)), dossier_ref=str(d.get("dossier_ref", "")),
                due_date=date.fromisoformat(d["due_date"]) if d.get("due_date") else None, related=related, user=request.user)
        except (ValidationError, ValueError) as e:
            return _error(e) if isinstance(e, ValidationError) else Response({"detail": "Montant ou date invalide."}, status=400)
        return Response({"detail": f"Facture n° {inv.display_number} émise et envoyée à {inv.payer_email}.", "invoice": _invoice(inv, True)})
    qs = Invoice.objects.all()
    status = request.query_params.get("etat", "")
    if status:
        qs = qs.filter(status=status)
    q = request.query_params.get("q", "").strip()
    if q:
        qs = qs.filter(Q(payer_name__icontains=q) | Q(payer_organization__icontains=q) | Q(payer_email__icontains=q)
                       | Q(dossier_ref__icontains=q) | Q(number=int(q.lstrip("0") or 0) if q.isdigit() else -1))
    return Response({"overview": services.overview(), "invoices": [_invoice(i) for i in qs[:200]],
                     "statuses": [{"value": v, "label": l} for v, l in Invoice.Status.choices],
                     "methods": [{"value": m.value, "label": m.label} for m in services.ACCEPTED_METHODS],
                     "can_read_log": can_read_log(request.user)})


def _get(pk):
    inv = Invoice.objects.filter(pk=pk).first()
    if inv is None:
        raise Http404
    return inv


@finance_api(["GET"])
def invoice_detail(request, pk):
    return Response(_invoice(_get(pk), True))


@finance_api(["POST"])
def invoice_action(request, pk, action):
    inv = _get(pk)
    d = request.data
    try:
        if action == "paiement":
            proof = request.FILES.get("proof")
            if proof is not None and proof.content_type not in PROOF_TYPES:
                return Response({"detail": "Pièce justificative : PDF, JPG ou PNG."}, status=400)
            _, rec = services.record_payment(inv, amount_fcfa=int(str(d.get("amount_fcfa", "0")).replace(" ", "") or 0),
                                             method=str(d.get("method", "")), transaction_ref=str(d.get("transaction_ref", "")),
                                             paid_on=date.fromisoformat(d["paid_on"]) if d.get("paid_on") else None, proof=proof,
                                             user=request.user, note=str(d.get("note", "")))
            msg = f"Paiement enregistré : reçu {rec.number} envoyé à {inv.payer_email}."
        elif action == "renvoyer":
            msg = f"Facture renvoyée à {inv.payer_email}." if services.send_invoice(inv) else "L'e-mail n'a pas pu partir."
        elif action == "annuler":
            services.cancel_invoice(inv, request.user, str(d.get("reason", "")))
            msg = "Facture annulée."
        else:
            return Response({"detail": "Action inconnue."}, status=400)
    except ValueError:
        return Response({"detail": "Montant ou date invalide."}, status=400)
    except ValidationError as e:
        return _error(e)
    inv.refresh_from_db()
    return Response({"detail": msg, "invoice": _invoice(inv, True)})


@finance_api(["POST"])
def payment_refund(request, pk):
    p = Payment.objects.filter(pk=pk).first()
    if p is None:
        raise Http404
    try:
        rec = services.refund(p, request.user, str(request.data.get("reason", "")))
    except ValidationError as e:
        return _error(e)
    return Response({"detail": f"Remboursement enregistré : reçu {rec.number} envoyé.", "invoice": _invoice(p.invoice, True)})


@finance_api(["POST"])
def payment_check(request, pk, action):
    """Paiement déclaré par le payeur : « confirmer » (reçu envoyé) ou « rejeter » (message « n'a pas pu être confirmé »)."""
    p = Payment.objects.select_related("invoice").filter(pk=pk).first()
    if p is None:
        raise Http404
    try:
        if action == "confirmer":
            rec = services.confirm_declared(p, request.user)
            msg = f"Paiement confirmé : reçu {rec.number} envoyé à {p.invoice.payer_email}."
        elif action == "rejeter":
            services.reject_declared(p, request.user, str(request.data.get("reason", "")))
            msg = "Paiement rejeté : le payeur est prévenu et peut réessayer."
        else:
            return Response({"detail": "Action inconnue."}, status=400)
    except ValidationError as e:
        return _error(e)
    p.invoice.refresh_from_db()
    return Response({"detail": msg, "invoice": _invoice(p.invoice, True)})


@finance_api(["POST"])
def receipt_action(request, pk, action):
    r = Receipt.objects.select_related("payment__invoice").filter(pk=pk).first()
    if r is None:
        raise Http404
    try:
        if action == "rectifier":
            d = request.data
            new = services.rectify(r, request.user, method=d.get("method") or None, transaction_ref=d.get("transaction_ref"),
                                   payer_name=d.get("payer_name") or None, reason=str(d.get("reason", "")))
            msg = f"Reçu rectificatif {new.number} émis et envoyé."
        elif action == "renvoyer":
            msg = f"Reçu {r.number} renvoyé." if services.send_receipt(r) else "L'e-mail n'a pas pu partir."
        else:
            return Response({"detail": "Action inconnue."}, status=400)
    except ValidationError as e:
        return _error(e)
    return Response({"detail": msg, "invoice": _invoice(r.payment.invoice, True)})


@finance_api(["GET"])
def staff_file(request, kind, pk):
    if kind == "facture":
        inv = _get(pk)
        return _file(inv.pdf, f"facture-{inv.display_number}.pdf")
    if kind == "recu":
        r = Receipt.objects.filter(pk=pk).first()
        return _file(r.pdf if r else None, f"{r.number}.pdf" if r else "")
    if kind == "justificatif":
        p = Payment.objects.filter(pk=pk).first()
        name = p.proof.name.rsplit("/", 1)[-1] if p and p.proof else ""
        return _file(p.proof if p else None, name, "application/pdf" if name.endswith(".pdf") else "image/jpeg")
    raise Http404


@finance_api(["GET"])
def export(request):
    services.log(request.user, "Export comptable")
    response = HttpResponse(services.export_csv(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="export-comptable-urban-hub-connect.csv"'
    return response


@finance_api(["GET"])
def journal(request):
    if not can_read_log(request.user):
        return Response({"detail": "Journal réservé au rôle Finance."}, status=403)
    return Response([{"at": l.at.isoformat(), "user": l.user.get_username() if l.user else "système", "action": l.action, "detail": l.detail}
                     for l in Log.objects.select_related("user")[:300]])


# ---------- Page publique de la facture (lien personnel) ----------
def _public(token):
    inv = Invoice.objects.filter(token=token).exclude(status=Invoice.Status.CANCELLED).first()
    if inv is None:
        raise Http404
    return inv


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def public_invoice(request, token):
    from apps.core.models import SiteSettings
    inv = _public(token)
    s = SiteSettings.load()
    receipts = Receipt.objects.filter(payment__invoice=inv).order_by("issued_at")
    return Response({"number": inv.display_number, "kind": inv.get_kind_display(), "object": inv.object, "payer_name": inv.payer_name,
                     "amount": fcfa(inv.amount_fcfa), "paid": fcfa(inv.paid_fcfa()), "due": fcfa(inv.due_fcfa()), "due_fcfa": inv.due_fcfa(),
                     "status": inv.status, "status_label": inv.get_status_display(), "beneficiary": s.billing_issuer,
                     "bank_details": s.billing_bank_details, "online_payment": s.online_payment_enabled and inv.due_fcfa() > 0,
                     "mobile_number": s.billing_mobile_number,
                     "methods": [{"value": m.value, "label": m.label} for m in services.ACCEPTED_METHODS],
                     "to_check": [{"amount": fcfa(p.amount_fcfa), "method": p.get_method_display(), "transaction_ref": p.transaction_ref}
                                  for p in inv.payments.filter(status=Payment.Status.TO_CHECK)],
                     "receipts": [{"number": r.number, "kind": r.get_kind_display(), "amount": fcfa(abs(r.amount_fcfa)),
                                   "issued_at": r.issued_at.isoformat()} for r in receipts]})


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def public_file(request, token, number=None):
    inv = _public(token)
    if number is None:
        return _file(inv.pdf, f"facture-{inv.display_number}.pdf")
    r = Receipt.objects.filter(payment__invoice=inv, number=number).first()
    return _file(r.pdf if r else None, f"{number}.pdf")


class DeclareThrottle(ScopedRateThrottle):
    scope = "form"


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([DeclareThrottle])
def public_declare(request, token):
    """« J'ai payé » : le payeur déclare son paiement Wave, Orange Money ou virement ; la Coordination le vérifie."""
    inv = _public(token)
    proof = request.FILES.get("proof")
    if proof is not None and proof.content_type not in PROOF_TYPES:
        return Response({"proof": ["Capture ou justificatif : PDF, JPG ou PNG."]}, status=400)
    try:
        from apps.core.validators import validate_upload_size
        if proof is not None:
            validate_upload_size(proof)
        services.declare_payment(inv, amount_fcfa=int(str(request.data.get("amount_fcfa", "0")).replace(" ", "") or 0),
                                 method=str(request.data.get("method", "")), transaction_ref=str(request.data.get("transaction_ref", "")),
                                 proof=proof)
    except ValueError:
        return Response({"detail": "Montant invalide."}, status=400)
    except ValidationError as e:
        return _error(e)
    return Response({"detail": "Merci : votre paiement est déclaré. La Coordination vérifie sa réception, puis vous envoie votre reçu "
                               "par e-mail. Aucune somme supplémentaire n'est due d'ici là."})
