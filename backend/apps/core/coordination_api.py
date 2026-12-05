"""API de l'Espace Coordination : réservée au personnel (rôles ADMIN / COORDINATION), authentification par session."""
import logging
from datetime import date, timedelta

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import authenticate, login, logout
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.events.models import (AwardApplication, BusinessConnectRegistration, Event, EventRequest, GalaRequest, StandRequest,
                                VolunteerApplication)
from apps.contact.models import ContactMessage
from apps.map.models import MapPlace, PlaceSuggestion
from apps.memberships import accounts as acc
from apps.memberships import network as net
from apps.memberships import services as ms
from apps.memberships.models import ConnectionRequest, Membership, MembershipCategory, Opportunity, ProfileChange
from apps.news.models import Article
from apps.newsletter.models import NewsletterSubscriber
from apps.organizations.models import Organization, ValidationStatus as VS
from apps.partnerships.models import PartnershipApplication
from apps.press.models import PressAccreditation
from apps.users.models import User

logger = logging.getLogger(__name__)
OPEN = ("pending", "reviewing", "incomplete")


def get(obj, path, default=""):
    """Lecture tolérante : get(o, "category.name") renvoie default si un maillon n'existe pas."""
    cur = obj
    for part in path.split("."):
        cur = getattr(cur, part, None)
        if cur is None:
            return default
    return cur


def label(obj, field):
    """Libellé lisible d'un champ, qu'il soit un champ à choix, une relation ou un texte."""
    display = getattr(obj, f"get_{field}_display", None)
    if callable(display):
        return display()
    value = getattr(obj, field, None)
    return "" if value is None else str(value)


def names(obj, field):
    try:
        return [str(x) for x in getattr(obj, field).all()]
    except Exception:
        return []


def safe(fn, default=None, what=""):
    try:
        return fn()
    except Exception:
        logger.exception("Espace Coordination : calcul impossible (%s)", what)
        return default


def is_coordination(user):
    return bool(user and user.is_authenticated and user.is_active and (user.is_superuser or user.role in User.STAFF_ROLES))


class IsCoordinationStaff(BasePermission):
    def has_permission(self, request, view):
        return is_coordination(request.user)


def is_reception(user):
    """Coordination, ou agent d'accueil : contrôle des badges uniquement (ni dossiers, ni administration)."""
    return is_coordination(user) or bool(user and user.is_authenticated and user.is_active and user.role == User.Role.ACCUEIL)


class IsReception(BasePermission):
    def has_permission(self, request, view):
        return is_reception(request.user)


def is_awards_team(user):
    return bool(user and user.is_authenticated and user.is_active and user.role == User.Role.AWARDS)


def is_console(user):
    """Comptes admis dans l'Espace Coordination : Coordination, Accueil (badges), Équipe Awards (candidatures) ou Finance."""
    return is_reception(user) or is_awards_team(user) or bool(
        user and user.is_authenticated and user.is_active and user.role == User.Role.FINANCE)


class IsConsole(BasePermission):
    def has_permission(self, request, view):
        return is_console(request.user)


def console_api(methods):
    def decorator(fn):
        fn = permission_classes([IsConsole])(fn)
        fn = authentication_classes([SessionAuthentication])(fn)
        return api_view(methods)(fn)
    return decorator


def _allowed_kinds(user):
    """Files visibles : toutes pour la Coordination ; seulement les candidatures aux Awards pour l'Équipe Awards."""
    return list(KINDS) if is_coordination(user) else (["awards"] if is_awards_team(user) else [])


def reception_api(methods):
    """Vue réservée à l'accueil le jour J (Coordination ou rôle Accueil)."""
    def decorator(fn):
        fn = permission_classes([IsReception])(fn)
        fn = authentication_classes([SessionAuthentication])(fn)
        return api_view(methods)(fn)
    return decorator


def staff_api(methods):
    """Vue DRF réservée à la Coordination. Ordre voulu : permissions et authentification posées AVANT api_view."""
    def decorator(fn):
        fn = permission_classes([IsCoordinationStaff])(fn)
        fn = authentication_classes([SessionAuthentication])(fn)
        return api_view(methods)(fn)
    return decorator


def audit(user, obj, message):
    """Trace chaque action dans le journal de l'administration Django (visible par les développeurs)."""
    LogEntry.objects.log_action(user.pk, ContentType.objects.get_for_model(obj).pk, obj.pk, str(obj)[:200], CHANGE, message)


def rows(*pairs):
    return [[k, str(v)] for k, v in pairs if v not in (None, "", [])]


# ---------- Files « à traiter » ----------
def _status_actions(obj):
    from . import dossiers
    if isinstance(obj, EventRequest) and obj.status == "waitlist":
        return [{"id": "accept", "label": "Confirmer et envoyer le badge", "tone": "primary"},
                {"id": "reject", "label": "Refuser", "tone": "danger"}]
    acts = [{"id": "accept", "label": "Accepter", "tone": "primary"}, {"id": "reject", "label": "Refuser", "tone": "danger"}]
    if obj.status != "reviewing":
        acts.append({"id": "review", "label": "Marquer « en cours d'examen »", "tone": "neutral"})
    if dossiers.is_dossier(obj) and obj.status != "incomplete":
        acts.append({"id": "incomplete", "label": "Demander un complément", "tone": "neutral", "form": "complement"})
    return acts


def _org_actions(o):
    if o.validation_status == VS.ACCEPTED:
        acts = [] if ms.publication_blocker(o) else [{"id": "publish", "label": "Publier sur le site", "tone": "primary"}]
        return acts + [{"id": "reject", "label": "Refuser", "tone": "danger"}]
    acts = [{"id": "accept", "label": "Accepter", "tone": "primary"}, {"id": "reject", "label": "Refuser", "tone": "danger"}]
    if o.validation_status != VS.REVIEWING:
        acts.append({"id": "review", "label": "Marquer « en cours d'examen »", "tone": "neutral"})
    return acts


KINDS = {
    "organizations": dict(
        label="Fiches de l'annuaire", model=Organization,
        # fiches à valider, et fiches acceptées hors adhésion à publier (celles d'un dossier se publient au paiement)
        qs=lambda: Organization.objects.filter(Q(validation_status__in=OPEN) | Q(validation_status=VS.ACCEPTED, is_published=False,
                                                                                hidden_by_member=False, membership__isnull=True)).select_related(),
        title=lambda o: get(o, "name"), subtitle=lambda o: " · ".join(x for x in (label(o, "pole"), label(o, "college"), label(o, "sector")) if x),
        actions=_org_actions,
        state=lambda o: "Acceptée, pas encore publiée" if o.validation_status == VS.ACCEPTED else o.get_validation_status_display(),
        details=lambda o: rows(("Représentant", get(o, "representative_name")), ("Fonction", get(o, "representative_role")),
                               ("Téléphone", get(o, "representative_phone")), ("E-mail", get(o, "representative_email")),
                               ("Quartier", get(o, "neighborhood")), ("Présentation", str(get(o, "description"))[:400]),
                               ("Dossier d'adhésion", _org_dossier(o)))),
    "memberships": dict(
        label="Adhésions", model=Membership,
        qs=lambda: Membership.objects.filter(status__in=[Membership.Status.RECEIVED, Membership.Status.REVIEWING, Membership.Status.ACCEPTED]).select_related("category", "organization"),
        title=lambda o: o.name, subtitle=lambda o: _membership_subtitle(o), state=lambda o: o.get_status_display(),
        actions=lambda o: _membership_actions(o), details=lambda o: _membership_details(o)),
    "members": dict(
        label="Membres à jour", model=Membership,
        qs=lambda: Membership.objects.filter(status=Membership.Status.ACTIVE, valid_until__gte=timezone.localdate()).select_related("category", "organization"),
        search=lambda qs, value: qs.filter(Q(name__icontains=value) | Q(representative__icontains=value) |
                                           Q(email__icontains=value) | Q(reference__icontains=value)),
        title=lambda o: o.name, subtitle=lambda o: _membership_subtitle(o), state=lambda o: o.get_status_display(),
        actions=lambda o: _membership_actions(o), details=lambda o: _membership_details(o)),
    "renewals": dict(
        label="Cotisations à renouveler", model=Membership,
        qs=lambda: Membership.objects.filter(Q(status=Membership.Status.EXPIRED) | Q(status=Membership.Status.ACTIVE, valid_until__lt=timezone.localdate() + timedelta(days=30))).select_related("category", "organization"),
        title=lambda o: o.name, subtitle=lambda o: _membership_subtitle(o),
        state=lambda o: "Cotisation échue" if o.status == Membership.Status.EXPIRED else f"Échéance le {o.valid_until:%d/%m/%Y}",
        actions=lambda o: _membership_actions(o), details=lambda o: _membership_details(o)),
    "suspended": dict(
        label="Adhésions suspendues", model=Membership,
        qs=lambda: Membership.objects.filter(status=Membership.Status.SUSPENDED).select_related("category", "organization"),
        title=lambda o: o.name, subtitle=lambda o: _membership_subtitle(o), state=lambda o: o.get_status_display(),
        actions=lambda o: _membership_actions(o), details=lambda o: _membership_details(o)),
    "profile-changes": dict(
        label="Modifications de fiches", model=ProfileChange,
        qs=lambda: ProfileChange.objects.filter(status=ProfileChange.Status.PENDING).select_related("organization", "requested_by"),
        title=lambda o: o.organization.name, subtitle=lambda o: "Modification de la fiche demandée par le membre",
        actions=lambda o: [{"id": "accept", "label": "Approuver et publier", "tone": "primary"}, {"id": "reject", "label": "Refuser", "tone": "danger"}],
        details=lambda o: _change_details(o)),
    "connections": dict(
        label="Mises en relation", model=ConnectionRequest,
        qs=lambda: ConnectionRequest.objects.filter(status=ConnectionRequest.Status.PENDING).select_related("sender", "recipient", "opportunity"),
        title=lambda o: f"{o.sender.name} → {o.recipient.name}",
        subtitle=lambda o: f"Réponse à l'annonce « {o.opportunity.title} »" if o.opportunity else "Demande de mise en relation",
        actions=lambda o: [{"id": "accept", "label": "Transmettre à l'organisation", "tone": "primary"}, {"id": "reject", "label": "Refuser", "tone": "danger"}],
        details=lambda o: rows(("Message", o.message), ("Demandeur", o.sender.representative or o.sender.name), ("Téléphone du demandeur", o.sender.phone),
                               ("E-mail du demandeur", o.sender.email), ("Destinataire", o.recipient.name),
                               ("E-mail de contact du destinataire", o.recipient.representative_email or o.recipient.email))),
    "opportunities": dict(
        label="Annonces Urban Opportunities", model=Opportunity,
        qs=lambda: Opportunity.objects.filter(status=Opportunity.Status.PENDING).select_related("organization", "type"),
        title=lambda o: o.title, subtitle=lambda o: f"{o.type.name} · {o.organization.name}",
        actions=lambda o: [{"id": "accept", "label": "Publier l'annonce", "tone": "primary"}, {"id": "reject", "label": "Refuser", "tone": "danger"}],
        details=lambda o: rows(("Description", o.description), ("Date limite", f"{o.deadline:%d/%m/%Y}" if o.deadline else ""))),
    "partnerships": dict(
        label="Demandes de partenariat", model=PartnershipApplication, qs=lambda: PartnershipApplication.objects.filter(status__in=OPEN).select_related(),
        title=lambda o: get(o, "company"), subtitle=lambda o: label(o, "tier") or "Formule non précisée", actions=_status_actions,
        details=lambda o: rows(("Secteur", get(o, "sector")), ("Contact", get(o, "contact_name")), ("Fonction", get(o, "role")),
                               ("Téléphone", get(o, "phone")), ("E-mail", get(o, "email")),
                               ("Souhaite en discuter", "oui" if get(o, "wants_discussion", False) else ""),
                               ("Partenariat institutionnel", "oui" if get(o, "institutional", False) else ""),
                               ("Apport en nature", get(o, "in_kind_description") if get(o, "in_kind", False) else ""),
                               ("Message", get(o, "message")))),
    "accreditations": dict(
        label="Accréditations presse", model=PressAccreditation, qs=lambda: PressAccreditation.objects.filter(status__in=OPEN),
        title=lambda o: get(o, "name"), subtitle=lambda o: f"{label(o, 'request_type')} · {get(o, 'media')}", actions=_status_actions,
        details=lambda o: rows(("Fonction", get(o, "role")), ("Téléphone", get(o, "phone")), ("E-mail", get(o, "email")),
                               ("Jours de présence", get(o, "attendance_days")), ("Couverture", get(o, "coverage")),
                               ("Invités de la délégation", get(o, "guests")))),
    "awards": dict(
        label="Candidatures Awards", model=AwardApplication, qs=lambda: AwardApplication.objects.filter(status__in=OPEN).select_related(),
        title=lambda o: get(o, "applicant_name"),
        subtitle=lambda o: " + ".join(x for x in (label(o, "category"), label(o, "category_2")) if x), actions=_status_actions,
        details=lambda o: rows(("Commune", get(o, "commune")), ("E-mail", get(o, "email")), ("Téléphone", get(o, "phone")),
                               ("Présentée par", get(o, "submitter_name") if get(o, "on_behalf", False) else ""),
                               ("Candidature", str(get(o, "description"))[:400]), ("Éléments probants", str(get(o, "evidence"))[:400]),
                               ("Pièces jointes", str(sum(1 for f in ("supporting_document", "document_2", "document_3") if get(o, f))) or ""))),
    "business-connect": dict(
        label="Inscriptions Business Connect", model=BusinessConnectRegistration,
        qs=lambda: BusinessConnectRegistration.objects.filter(status__in=OPEN).select_related(),
        title=lambda o: get(o, "participant_name"), subtitle=lambda o: label(o, "event"), actions=_status_actions,
        details=lambda o: rows(("Organisation", get(o, "organization")), ("E-mail", get(o, "email")), ("Téléphone", get(o, "phone")),
                               ("Propose", get(o, "what_offers")), ("Recherche", get(o, "what_needs")),
                               ("Objectif", get(o, "objective")), ("Fonction", get(o, "job_title")),
                               ("Disponibilités", ", ".join(str(x) for x in o.slots.all()) or " et ".join(get(o, "days", []) or [])),
                               ("Rencontres souhaitées", get(o, "preferred_meetings")))),
    "event-requests": dict(
        label="Demandes liées aux événements", model=EventRequest,
        # + inscriptions en liste d'attente (jauge atteinte) : la Coordination les confirme quand une place se libère
        qs=lambda: EventRequest.objects.filter(Q(status__in=OPEN) | Q(status="waitlist", kind__in=EventRequest.BADGE_KINDS)),
        title=lambda o: get(o, "name"), subtitle=lambda o: " · ".join(x for x in (label(o, "kind"), get(o, "organization")) if x),
        actions=_status_actions,
        details=lambda o: rows(("E-mail", get(o, "email")), ("Téléphone", get(o, "phone")), ("Circuit", label(o, "circuit")),
                               ("Choix", " ; ".join(o.options_display())), ("Propose", get(o, "what_offers")),
                               ("Recherche", get(o, "what_needs")),
                               ("Décharge acceptée", "oui" if get(o, "accept_waiver", False) else ""), ("Message", get(o, "message")))),
    "volunteers": dict(
        label="Candidatures de bénévoles", model=VolunteerApplication, qs=lambda: VolunteerApplication.objects.filter(status__in=OPEN),
        title=lambda o: get(o, "name"), subtitle=lambda o: ", ".join(names(o, "missions")) or "Aucune mission précisée", actions=_status_actions,
        details=lambda o: rows(("E-mail", get(o, "email")), ("Téléphone", get(o, "phone")), ("Commune", get(o, "commune")),
                               ("Jours", " et ".join(get(o, "days", []) or [])), ("Disponibilités", get(o, "availability")),
                               ("Charte acceptée", "oui" if get(o, "accept_charter", False) else "non"),
                               ("Photos", "accepte" if get(o, "photo_consent", False) else "n'accepte pas"),
                               ("Message", get(o, "message")))),
    "gala": dict(
        label="Demandes d'information Gala", model=GalaRequest, qs=lambda: GalaRequest.objects.filter(status__in=OPEN),
        title=lambda o: get(o, "name"), subtitle=lambda o: f"{label(o, 'interest')} · {get(o, 'seats')} place(s)", actions=_status_actions,
        details=lambda o: rows(("Organisation", get(o, "organization")), ("E-mail", get(o, "email")), ("Téléphone", get(o, "phone")),
                               ("Message", get(o, "message")))),
    "stands": dict(
        label="Demandes de stand", model=StandRequest, qs=lambda: StandRequest.objects.filter(status__in=OPEN),
        title=lambda o: get(o, "structure"), subtitle=lambda o: f"{label(o, 'space')} · {get(o, 'commune')}", actions=_status_actions,
        details=lambda o: rows(("Responsable", get(o, "manager")), ("Téléphone", get(o, "phone")), ("E-mail", get(o, "email")),
                               ("Produits ou services", get(o, "products")), ("Besoins d'installation", get(o, "needs")),
                               ("Personnes sur le stand", get(o, "team_size")), ("Message", get(o, "message")))),
    "suggestions": dict(
        label="Lieux suggérés pour la carte", model=PlaceSuggestion, qs=lambda: PlaceSuggestion.objects.filter(status__in=OPEN).select_related(),
        title=lambda o: get(o, "name"), subtitle=lambda o: label(o, "category"), actions=_status_actions,
        details=lambda o: rows(("Adresse", get(o, "address")), ("Horaires", get(o, "opening_hours")), ("Téléphone du lieu", get(o, "phone")),
                               ("E-mail du lieu", get(o, "email")), ("Description", get(o, "description")),
                               ("Proposé par", f"{get(o, 'submitter_name')} ({get(o, 'submitter_email')})"))),
    "messages": dict(
        label="Messages reçus", model=ContactMessage, qs=lambda: ContactMessage.objects.filter(is_handled=False),
        title=lambda o: f"{get(o, 'name')} · {label(o, 'subject')}", subtitle=lambda o: get(o, "email"),
        actions=lambda o: [{"id": "handle", "label": "Marquer comme traité", "tone": "primary"}],
        details=lambda o: rows(("Message", get(o, "message")), ("Téléphone", get(o, "phone")), ("Organisation", get(o, "organization")))),
}


MS = Membership.Status


def _membership_subtitle(m):
    return f"{m.category.name} · {m.category.amount_fcfa} FCFA" if m.category else "Catégorie à choisir"


def _membership_actions(m):
    acts = []
    if m.status == MS.ACTIVE:
        acts.append({"id": "resend_invitation", "label": "Renvoyer le lien d'accès", "tone": "neutral"})
    if m.status in (MS.RECEIVED, MS.REVIEWING, MS.ACCEPTED):
        acts.append({"id": "set_category", "label": "Changer la catégorie" if m.category else "Choisir la catégorie",
                     "tone": "neutral" if m.category else "primary", "form": "category",
                     "options": [{"value": c.slug, "label": f"{c.name} · {c.amount_fcfa} FCFA"} for c in MembershipCategory.objects.filter(is_active=True)]})
    if m.status == MS.RECEIVED:
        acts += [{"id": "review", "label": "Marquer « en cours d'examen »", "tone": "neutral"}, {"id": "accept", "label": "Accepter la demande", "tone": "primary"}]
    elif m.status == MS.REVIEWING:
        acts.append({"id": "accept", "label": "Accepter la demande", "tone": "primary"})
    elif m.status == MS.ACCEPTED:
        acts.append({"id": "send_bulletin", "label": "Renvoyer le bulletin et la Charte" if m.charter_sent_at else "Envoyer le bulletin et la Charte", "tone": "neutral"})
    if m.status in (MS.ACCEPTED, MS.ACTIVE, MS.EXPIRED) and not m.charter_signed_on:
        acts.append({"id": "charter_received", "label": "Charte signée reçue", "tone": "neutral"})
    if m.status in (MS.ACCEPTED, MS.ACTIVE, MS.EXPIRED) and m.category:
        acts.append({"id": "payment", "label": "Enregistrer le renouvellement" if m.activated_at else "Enregistrer le paiement", "tone": "primary",
                     "form": "payment", "amount": m.category.amount_fcfa})
    if m.status in (MS.ACCEPTED, MS.ACTIVE, MS.EXPIRED) and not m.organization_id and m.category and m.category.public_listing:
        acts.append({"id": "create_listing", "label": "Créer la fiche à partir de la demande", "tone": "primary"})
    if m.status == MS.SUSPENDED:
        acts.append({"id": "reinstate", "label": "Réactiver l'adhésion", "tone": "primary"})
    if m.status in (MS.ACCEPTED, MS.ACTIVE, MS.EXPIRED, MS.SUSPENDED) and ms.last_payment(m):
        acts.append({"id": "cancel_payment", "label": "Annuler le dernier paiement (erreur de saisie)", "tone": "danger"})
    if m.status in (MS.RECEIVED, MS.REVIEWING, MS.ACCEPTED):
        acts.append({"id": "reject", "label": "Refuser", "tone": "danger"})
    if m.status in (MS.ACTIVE, MS.EXPIRED):
        acts.append({"id": "suspend", "label": "Suspendre", "tone": "danger"})
    return acts


def _org_dossier(o):
    m = ms.membership_of(o)
    return f"{m.reference} · {m.get_status_display()}" if m else "Aucun (fiche hors adhésion)"


def _membership_details(m):
    org = m.organization
    pays = "\n".join(f"{p.paid_on:%d/%m/%Y} · {p.amount_fcfa} FCFA · {p.get_method_display()}" + (f" · {p.reference}" if p.reference else "")
                     + (" · ANNULÉ" if p.cancelled else "") for p in m.payments.all()[:8])
    listing = "Aucune fiche liée"
    if org:
        listing = f"{org.name} ({'publiée' if org.is_published else 'retirée par le membre' if org.hidden_by_member else 'non publiée'})"
        if not (m.category and m.category.public_listing):
            listing += " · catégorie sans fiche publique"
    return rows(("Référence", m.reference), ("Représentant", m.representative), ("Fonction", m.role), ("Téléphone", m.phone), ("E-mail", m.email),
                ("Fiche Annuaire", listing),
                ("Bulletin et Charte envoyés le", f"{m.charter_sent_at:%d/%m/%Y}" if m.charter_sent_at else ""),
                ("Charte signée", f"reçue le {m.charter_signed_on:%d/%m/%Y}" if m.charter_signed_on else ("non reçue" if m.status != MS.RECEIVED else "")),
                ("Paiements", pays), ("Valable jusqu'au", f"{m.valid_until:%d/%m/%Y}" if m.valid_until else ""),
                ("Membre fondateur", "oui" if m.is_founder else ""),
                ("Compte membre", acc.account_state(m) if m.status in (MS.ACTIVE, MS.EXPIRED, MS.SUSPENDED) else ""), ("Notes", m.notes))


def _apply_membership(obj, action, user, data):
    data = data or {}
    try:
        if action == "resend_invitation":
            account, _ = acc.ensure_account(obj)
            if not acc.send_invitation(obj, account, resend=True):
                raise ValidationError("Le lien d'accès n'a pas pu être envoyé. Vérifiez l'adresse e-mail et la configuration d'envoi.")
            return "Lien d'accès envoyé par e-mail au membre."
        if action == "review":
            ms.review(obj)
            return "Dossier marqué « en cours d'examen »."
        if action == "accept":
            ms.accept(obj)
            from .acceptance import after_accept
            return "Demande acceptée. Envoyez maintenant le bulletin d'adhésion." + after_accept(obj)
        if action == "reject":
            return "Demande refusée." + ms.reject(obj)
        if action == "reinstate":
            ms.reinstate(obj)
            return ("Adhésion réactivée : la fiche revient dans l'Annuaire et l'accès membre est rétabli." if obj.status == MS.ACTIVE
                    else "Adhésion réactivée, mais la cotisation est échue : enregistrez le renouvellement pour rétablir l'accès.")
        if action == "cancel_payment":
            payment = ms.last_payment(obj)
            if payment is None:
                raise ValidationError("Aucun paiement à annuler.")
            return ms.cancel_payment(payment, user)
        if action == "charter_received":
            ms.record_charter(obj)
            return "Charte signée enregistrée."
        if action == "create_listing":
            org = ms.ensure_listing(obj)
            if org is None:
                raise ValidationError("Aucune fiche n'a été créée : ce dossier en a déjà une, ou sa catégorie ne comporte pas de fiche publique.")
            ms.sync_organization(obj)
            org.refresh_from_db()
            return (f"Fiche « {org.name} » créée" + (" et publiée dans l'Annuaire." if org.is_published else " : elle sera publiée au paiement.")
                    + " Le membre peut la compléter depuis l'Espace membres.")
        if action == "suspend":
            ms.suspend(obj)
            return "Adhésion suspendue : la fiche est retirée de l'Annuaire."
        if action == "send_bulletin":
            warn = "" if ms.charter_available() else (" Attention : aucune Charte n'est déposée sur le site (Documents, catégorie « Charte », "
                                                       "téléchargeable publiquement) : l'e-mail ne contient pas de lien vers la Charte.")
            sent = ms.send_bulletin(obj)
            return ("Bulletin et Charte envoyés par e-mail." if sent else "Enregistré, mais l'e-mail n'a pas pu être envoyé." + ms.mail_note(obj, False)) + warn
        if action == "set_category":
            cat = MembershipCategory.objects.filter(slug=str(data.get("category", "")), is_active=True).first()
            if not cat:
                raise ValidationError("Catégorie inconnue.")
            already_sent = ms.set_category(obj, cat)
            return "Catégorie enregistrée." + (" Le bulletin envoyé indiquait l'ancien montant : renvoyez-le." if already_sent else "")
        if action == "payment":
            try:
                amount = int(str(data.get("amount", "")).replace(" ", ""))
            except ValueError:
                raise ValidationError("Montant invalide.")
            try:
                paid_on = date.fromisoformat(str(data["paid_on"])) if data.get("paid_on") else None
            except ValueError:
                raise ValidationError("Date invalide.")
            return ms.record_payment(obj, amount=amount, method=str(data.get("method", "")), reference=str(data.get("reference", "")),
                                     paid_on=paid_on, user=user)[1]
    except ms.DossierError as e:
        raise ValidationError(str(e))
    except acc.AccountError as e:
        raise ValidationError(str(e))
    raise ValidationError("Action inconnue.")


def _change_details(c):
    out = []
    for field, new in c.changes.items():
        before = acc._norm(field, getattr(c.organization, field)) or "(vide)"
        out += [[f"{acc.LABELS[field]} · avant", str(before)[:300]], [f"{acc.LABELS[field]} · après", str(new or "(vide)")[:300]]]
    if c.logo:
        out.append(["Logo", "Nouveau logo proposé"])
    return out


def _apply_profile_change(obj, action, user):
    try:
        if action == "accept":
            acc.approve_change(obj, user)
            return "Modification approuvée : la fiche publique est à jour."
        if action == "reject":
            acc.reject_change(obj, user)
            return "Modification refusée : la fiche publique reste inchangée."
    except acc.AccountError as e:
        raise ValidationError(str(e))
    raise ValidationError("Action inconnue.")


def _apply_network(kind, obj, action, user):
    try:
        if kind == "connections":
            if action == "accept":
                net.forward(obj, user)
                return "Demande transmise par e-mail à l'organisation."
            if action == "reject":
                net.decline(obj, user)
                return "Demande refusée : le demandeur en est informé."
        else:
            if action == "accept":
                net.approve_opportunity(obj, user)
                return "Annonce publiée : l'auteur en est informé."
            if action == "reject":
                net.reject_opportunity(obj, user)
                return "Annonce refusée : l'auteur en est informé."
    except net.NetworkError as e:
        raise ValidationError(str(e))
    raise ValidationError("Action inconnue.")


def _item(kind, o):
    k = KINDS[kind]
    return {"id": o.pk, "title": k["title"](o), "subtitle": k["subtitle"](o), "created_at": o.created_at.isoformat(),
            "state": k["state"](o) if "state" in k else _dossier_state(o), "details": k["details"](o), "actions": k["actions"](o)}


def _dossier_state(o):
    """Référence et statut des dossiers du Grand Week-End (ex. « BC-00012 · À compléter »)."""
    from . import dossiers
    return f"{dossiers.reference(o)} · {o.get_status_display()}" if dossiers.is_dossier(o) else None


def _apply(kind, obj, action, user, data=None):
    """Applique l'action ; retourne le message de confirmation. Lève ValidationError si interdit."""
    if kind in ("memberships", "members", "renewals", "suspended"):
        return _apply_membership(obj, action, user, data)
    if kind == "profile-changes":
        return _apply_profile_change(obj, action, user)
    if kind in ("connections", "opportunities"):
        return _apply_network(kind, obj, action, user)
    if kind == "messages":
        if action != "handle":
            raise ValidationError("Action inconnue.")
        obj.is_handled = True
        obj.save(update_fields=["is_handled", "updated_at"])
        return "Message marqué comme traité."
    if kind == "organizations":
        if action == "publish":
            blocker = ms.publication_blocker(obj)
            if blocker:
                raise ValidationError(blocker)
            obj.is_published = True
            msg = "Fiche publiée sur le site."
        else:
            status = {"accept": VS.ACCEPTED, "reject": VS.REJECTED, "review": VS.REVIEWING}.get(action)
            if not status:
                raise ValidationError("Action inconnue.")
            obj.validation_status, obj.reviewed_at, obj.reviewed_by = status, timezone.now(), user
            msg = {"accept": "Fiche acceptée (pas encore publiée).", "reject": "Fiche refusée.", "review": "Fiche marquée « en cours d'examen »."}[action]
        obj.save()
        m = ms.membership_of(obj)
        if m is not None:  # la fiche d'un adhérent à jour se publie dès qu'elle est acceptée
            ms.sync_organization(m)
            obj.refresh_from_db()
            if action == "accept":
                msg = ("Fiche acceptée et publiée : l'adhésion est à jour." if obj.is_published
                       else "Fiche acceptée : elle sera publiée quand la cotisation sera à jour.")
        return msg
    from . import dossiers
    if isinstance(obj, EventRequest) and obj.kind in EventRequest.BADGE_KINDS and obj.status == "waitlist" and action == "accept":
        from apps.events import badges
        sent = badges.issue(obj, force=True)  # place proposée : message distinct avec le badge
        return "Inscription confirmée : " + ("badge envoyé." if sent else "le badge n'a pas pu partir, renvoyez-le depuis l'accueil.")
    status = {"accept": "accepted", "reject": "rejected", "review": "reviewing", "incomplete": "incomplete"}.get(action)
    if not status:
        raise ValidationError("Action inconnue.")
    note = str((data or {}).get("note", "")).strip()
    if status == "incomplete" and not note:
        raise ValidationError("Précisez l'élément attendu.")
    obj.status = status
    if note:
        obj.internal_notes = f"{obj.internal_notes}\n\n[Complément demandé le {timezone.localtime():%d/%m/%Y}] {note}".strip()
    obj.save(update_fields=["status", "internal_notes", "updated_at"] if note else ["status", "updated_at"])
    msg = {"accepted": "Demande acceptée.", "rejected": "Demande refusée.", "reviewing": "Demande marquée « en cours d'examen ».",
           "incomplete": "Complément demandé."}[status]
    if dossiers.is_dossier(obj) and status != "reviewing":
        msg += " La personne est prévenue par e-mail." if dossiers.notify_decision(obj, note) else " L'e-mail n'a pas pu partir."
    if status == "accepted":
        from .acceptance import after_accept
        msg += after_accept(obj)
    if kind == "suggestions" and status == "accepted" and obj.latitude is not None and obj.longitude is not None:
        MapPlace.objects.create(name=obj.name, category=obj.category, address=obj.address, latitude=obj.latitude,
                                longitude=obj.longitude, description=obj.description, website=obj.website, phone=obj.phone,
                                email=obj.email, opening_hours=obj.opening_hours, image=obj.photo.name if obj.photo else "", is_published=False)
        msg += " Un lieu a été créé en brouillon pour la carte."
    return msg


# ---------- Contenus à publier ----------
def _article_state(a):
    if not a.is_published:
        return "Brouillon"
    return "Publié" if a.published_at and a.published_at <= timezone.now() else "Programmé"


def _content_actions(published):
    return [{"id": "unpublish", "label": "Retirer du site", "tone": "neutral"}] if published else [{"id": "publish", "label": "Publier", "tone": "primary"}]


CONTENT = {"articles": Article, "events": Event}


# ---------- Vues ----------
@ensure_csrf_cookie
def csrf(request):
    return JsonResponse({"detail": "ok"})


def _me(user):
    return {"username": user.get_username(), "name": user.get_full_name() or user.get_username(),
            "role": "ADMIN" if user.is_superuser else user.role}


class LoginView(APIView):
    authentication_classes, permission_classes = [], [AllowAny]
    throttle_classes, throttle_scope = [ScopedRateThrottle], "login"

    def post(self, request):
        user = authenticate(request._request, username=str(request.data.get("username", "")), password=str(request.data.get("password", "")))
        if not is_console(user):  # même message pour un mauvais mot de passe et un compte non autorisé
            return Response({"detail": "Identifiant ou mot de passe incorrect."}, status=400)
        login(request._request, user)
        return Response(_me(user))


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([AllowAny])
def logout_view(request):
    logout(request._request)
    return Response({"detail": "Déconnecté."})


@console_api(["GET"])
def me(request):
    return Response(_me(request.user))


@console_api(["GET"])
def summary(request):
    if not is_coordination(request.user):  # Équipe Awards : seulement ses files, sans statistiques du réseau
        allowed = _allowed_kinds(request.user)
        if not allowed:  # agent d'accueil : pas de tableau de bord
            return Response({"detail": "Accès réservé à la Coordination."}, status=403)
        queues = [{"kind": k, "label": KINDS[k]["label"], "count": safe(lambda k=k: KINDS[k]["qs"]().count(), 0, k)} for k in allowed]
        return Response({"queues": queues, "stats": [], "to_handle": sum(q["count"] for q in queues)})
    safe(ms.expire_overdue, 0, "échéances")  # met à jour les cotisations dépassées
    now = timezone.now()
    queues = [{"kind": k, "label": v["label"], "count": safe(lambda v=v: v["qs"]().count(), 0, k)} for k, v in KINDS.items()]
    stats = [
        {"label": "Membres à jour", "value": safe(lambda: Membership.objects.filter(status=Membership.Status.ACTIVE, valid_until__gte=timezone.localdate()).count(), 0, "membres")},
        {"label": "Fiches publiées dans l'annuaire", "value": safe(lambda: Organization.objects.public().count(), 0, "orgs")},
        {"label": "Abonnés à la newsletter", "value": safe(lambda: NewsletterSubscriber.objects.filter(is_active=True).count(), 0, "newsletter")},
        {"label": "Événements à venir", "value": safe(lambda: Event.objects.public().filter(start_date__gte=now).count(), 0, "events")},
        {"label": "Articles publiés", "value": safe(lambda: Article.objects.public().count(), 0, "articles")},
        {"label": "Articles en brouillon", "value": safe(lambda: Article.objects.filter(is_published=False).count(), 0, "drafts")},
    ]
    return Response({"queues": queues, "stats": stats, "to_handle": sum(q["count"] for q in queues if q["kind"] not in ("members", "suspended"))})


@console_api(["GET"])
def queue(request, kind):
    if kind not in KINDS:
        return Response({"detail": "Introuvable."}, status=404)
    if kind not in _allowed_kinds(request.user):
        return Response({"detail": "Accès réservé à la Coordination."}, status=403)
    queryset = KINDS[kind]["qs"]()
    search = request.query_params.get("search", "").strip()
    if search and "search" in KINDS[kind]:
        queryset = KINDS[kind]["search"](queryset, search)
    return Response({"label": KINDS[kind]["label"], "items": [_item(kind, o) for o in queryset.order_by("created_at")[:50]]})


@console_api(["POST"])
def queue_action(request, kind, pk, action):
    if kind not in KINDS:
        return Response({"detail": "Introuvable."}, status=404)
    if kind not in _allowed_kinds(request.user):
        return Response({"detail": "Accès réservé à la Coordination."}, status=403)
    obj = KINDS[kind]["qs"]().filter(pk=pk).first()
    if obj is None:
        return Response({"detail": "Cet élément a déjà été traité ou n'existe plus."}, status=404)
    try:
        message = _apply(kind, obj, action, request.user, request.data)
    except ValidationError as e:
        return Response({"detail": e.messages[0]}, status=400)
    audit(request.user, obj, f"Espace Coordination : {action}")
    return Response({"detail": message})


@staff_api(["GET"])
def content(request):
    articles = [{"id": a.pk, "title": a.title, "state": _article_state(a), "actions": _content_actions(a.is_published),
                 "admin_url": f"/admin/news/article/{a.pk}/change/"} for a in Article.objects.all()[:15]]
    events = [{"id": e.pk, "title": e.title, "state": "Publié" if e.is_published else "Masqué", "actions": _content_actions(e.is_published),
               "admin_url": f"/admin/events/event/{e.pk}/change/"} for e in Event.objects.order_by("-start_date")[:15]]
    return Response({"articles": articles, "events": events})


@staff_api(["POST"])
def content_action(request, kind, pk, action):
    model = CONTENT.get(kind)
    if not model or action not in ("publish", "unpublish"):
        return Response({"detail": "Introuvable."}, status=404)
    obj = model.objects.filter(pk=pk).first()
    if obj is None:
        return Response({"detail": "Élément introuvable."}, status=404)
    obj.is_published = action == "publish"
    obj.save()
    audit(request.user, obj, f"Espace Coordination : {action}")
    return Response({"detail": "Publié sur le site." if obj.is_published else "Retiré du site."})
