"""Suites automatiques d'une validation par la Coordination (cahier des charges du 5 décembre 2026) :
- adhésion, partenariat, stand : envoi de la Charte du réseau (une seule fois par dossier et par version) ;
- bénévole retenu : envoi de la Charte du bénévole ; le badge est délivré après signature ;
- presse : badge « Presse » ; délégation institutionnelle : badge « Institution » du référent et lien pour désigner ses invités ;
- stand : lien pour désigner les membres de l'équipe (badges « Exposant »).
Retourne une phrase pour le message de confirmation affiché à la Coordination."""
import logging

logger = logging.getLogger(__name__)


def _charter(kind, email, name, organization, source, pk):
    from apps.charters import services
    sig = services.request(kind, email, name, organization, source=source, dossier_id=pk)
    return " Charte envoyée pour signature en ligne." if sig else ""


def after_accept(obj):
    from apps.events import badges
    from apps.events.models import GuestQuota, StandRequest, VolunteerApplication
    from apps.memberships.models import Membership
    from apps.partnerships.models import PartnershipApplication
    from apps.press.models import PressAccreditation
    try:
        if isinstance(obj, Membership):
            return _charter("network", obj.email, obj.representative or obj.name, obj.name, "membership", obj.pk)
        if isinstance(obj, PartnershipApplication):
            return _charter("network", obj.email, obj.contact_name, obj.company, "partnership", obj.pk)
        if isinstance(obj, StandRequest):
            msg = _charter("network", obj.email, obj.manager, obj.structure, "stand", obj.pk)
            q = badges.team_quota(GuestQuota.Kind.EXHIBITOR, obj.manager, obj.email, obj.structure, obj.team_size)
            return msg + (f" Lien envoyé au responsable pour désigner son équipe ({q.quota} badge(s))." if q else "")
        if isinstance(obj, VolunteerApplication):
            return _charter("volunteer", obj.email, obj.name, obj.organization, "volunteer", obj.pk) + \
                " Le badge sera délivré après signature de la Charte du bénévole."
        if isinstance(obj, PressAccreditation):
            institution = obj.request_type == PressAccreditation.RequestType.INSTITUTION
            badges.staff_badge(obj.name, obj.email, "institution" if institution else "press", organization=obj.media,
                               job_title=obj.role, source=("accréditation", obj.pk))
            msg = " Badge émis et envoyé."
            if institution:
                guests = [line for line in (obj.guests or "").splitlines() if line.strip()]
                q = badges.team_quota(GuestQuota.Kind.DELEGATION, obj.name, obj.email, obj.media, len(guests))
                if q:
                    msg += f" Lien envoyé au référent pour désigner ses {q.quota} invité(s)."
            return msg
    except Exception:
        logger.exception("Suite de validation non appliquée (%s %s)", type(obj).__name__, getattr(obj, "pk", ""))
        return " Attention : la suite automatique (Charte ou badge) n'a pas pu être appliquée ; vérifiez le dossier."
    return ""
