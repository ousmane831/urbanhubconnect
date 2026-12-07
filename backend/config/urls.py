from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAdminUser

from apps.core import members_api as mb
from apps.core import content_api as c
from apps.core.sitemaps import SITEMAPS
from apps.core.forms_urls import urlpatterns as form_urls
from apps.map.api import MapCategoryListView, MapPlaceViewSet, route as map_route
from apps.organizations.api import OrganizationViewSet
from apps.core import coordination_api as co

from apps.core import members_network_api as mn
from apps.core import suivi_api as sv
from apps.events import badge_api as bd
from apps.events import bc_api as bcx
from apps.events import guests_api as gst
from apps.core import drafts_api as drf
from apps.charters import api as chx
from apps.billing import api as bil
from apps.campaigns import api as cp
from apps.core import announcements_api as ann
admin.site.site_header = "Urban Hub Connect · Coordination"
admin.site.site_title = "Urban Hub Connect"
admin.site.index_title = "Tableau de bord de la Coordination"

def robots(request):
    # Pages privées (badges, désinscription, espaces réservés) : jamais indexées.
    private = "".join(f"Disallow: {p}\n" for p in ("/admin/", "/api/", "/badge/", "/suivi/", "/invites/", "/charte/", "/facture/", "/desinscription/", "/coordination", "/espace-membres"))
    body = f"User-agent: *\nAllow: /\n{private}\nSitemap: {settings.SITE_URL}/sitemap.xml\n"
    return HttpResponse(body, content_type="text/plain")


router = DefaultRouter()
router.register("organizations", OrganizationViewSet, basename="organization")
router.register("events", c.EventViewSet, basename="event")
router.register("articles", c.ArticleViewSet, basename="article")
router.register("pages", c.PageViewSet, basename="page")
router.register("map/places", MapPlaceViewSet, basename="mapplace")

urlpatterns = [
    path("robots.txt", robots, name="robots"),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("admin/", admin.site.urls),
    path("api/map/categories/", MapCategoryListView.as_view(), name="map-categories"),
    path("api/map/route/", map_route, name="map-route"),
    # Documentation de l'API : réservée au personnel connecté à l'administration.
    path("api/schema/", SpectacularAPIView.as_view(authentication_classes=[SessionAuthentication], permission_classes=[IsAdminUser]), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema", authentication_classes=[SessionAuthentication],
                                                     permission_classes=[IsAdminUser]), name="docs"),
    path("api/site-settings/", c.SiteSettingsView.as_view(), name="site-settings"),
    path("api/actions/", c.ActionsView.as_view(), name="actions"),
    path("api/documents/", c.DocumentList.as_view(), name="documents"),
    path("api/press/", c.PressList.as_view(), name="press"),
    path("api/memberships/categories/", c.MembershipCategoryList.as_view(), name="membership-categories"),
    path("api/partnerships/tiers/", c.TierList.as_view(), name="partnership-tiers"),
    path("api/partnerships/partners/", c.PartnerList.as_view(), name="partners"),
    path("api/partnerships/band/", c.PartnerBandList.as_view(), name="partner-band"),
    path("api/events/categories/", c.EventCategoryList, name="event-categories"),
    path("api/articles/categories/", c.ArticleCategoryList, name="article-categories"),
    path("api/awards/categories/", c.AwardCategoryList, name="award-categories"),
    path("api/volunteers/missions/", c.VolunteerMissionList, name="volunteer-missions"),
    
    path("api/members/csrf/", co.csrf, name="member-csrf"),
    path("api/members/login/", mb.LoginView.as_view(), name="member-login"),
    path("api/members/logout/", mb.logout_view, name="member-logout"),
    path("api/members/me/", mb.me, name="member-me"),
    path("api/members/password-reset/", mb.PasswordResetRequestView.as_view(), name="member-password-reset"),
    path("api/members/set-password/", mb.SetPasswordView.as_view(), name="member-set-password"),
    path("api/members/profile/", mb.profile, name="member-profile"),
    path("api/members/listing/", mb.listing, name="member-listing"),
    path("api/members/connections/", mn.connections, name="member-connections"),
    path("api/members/opportunities/", mn.OpportunitiesView.as_view(), name="member-opportunities"),
    path("api/members/opportunities/types/", mn.OpportunityTypesView.as_view(), name="member-opportunity-types"),
    path("api/members/opportunities/<int:pk>/", mn.opportunity_update, name="member-opportunity-update"),
    path("api/members/opportunities/<int:pk>/close/", mn.opportunity_close, name="member-opportunity-close"),
    path("api/members/opportunities/<int:pk>/respond/", mn.opportunity_respond, name="member-opportunity-respond"),
    path("api/members/documents/", mn.documents, name="member-documents"),
    path("api/members/documents/<int:pk>/download/", mn.document_download, name="member-document-download"),
    path("api/members/directory/", mb.MemberDirectoryList.as_view(), name="member-directory"),
    path("api/members/directory/<slug:slug>/", mb.MemberDirectoryDetail.as_view(), name="member-directory-detail"),
    path("api/members/directory/<slug:slug>/contact/", mb.reveal_contact, name="member-reveal"),
    
    path("api/", include(form_urls)),
    path("api/", include(router.urls)),

    # b) dans urlpatterns, AVANT le path("api/", include(...)) général
    # Badges du Grand Week-End : page « Mon badge » (publique, code secret) et accueil le jour J (Coordination)
    path("api/badges/<str:token>/", bd.badge_detail, name="badge-detail"),
    path("api/badges/<str:token>/qr.png", bd.badge_qr, name="badge-qr"),
    path("api/badges/<str:token>/badge.png", bd.badge_image, name="badge-image"),
    path("api/badges/<str:token>/badge.pdf", bd.badge_pdf, name="badge-pdf"),
    path("api/badges/<str:token>/renvoyer/", bd.badge_resend, name="badge-resend"),
    path("api/coordination/checkin/", bd.checkin, name="coord-checkin"),
    path("api/coordination/checkin/search/", bd.checkin_search, name="coord-checkin-search"),
    path("api/coordination/checkin/resend/", bd.checkin_resend, name="coord-checkin-resend"),
    path("api/coordination/checkin/reissue/", bd.checkin_reissue, name="coord-checkin-reissue"),
    path("api/coordination/checkin/cancel/", bd.checkin_cancel, name="coord-checkin-cancel"),
    path("api/coordination/checkin/unsent/", bd.checkin_unsent, name="coord-checkin-unsent"),
    path("api/coordination/checkin/presences.csv", bd.attendance_export, name="coord-checkin-export"),
    path("api/gwe/places/", bd.places, name="gwe-places"),
    path("api/badges/<str:token>/coordonnees/", bd.badge_contact, name="badge-contact"),
    # Business Connect : créneaux publiés et rendez-vous
    path("api/business-connect/slots/", bcx.public_slots, name="bc-slots"),
    # Gala, invités d'un quota, brouillons
    path("api/gwe/gala/", gst.gala_info, name="gwe-gala"),
    path("api/invites/<str:token>/", gst.guests, name="quota-guests"),
    path("api/invites/<str:token>/<int:pk>/retirer/", gst.remove_guest, name="quota-guest-remove"),
    path("api/brouillons/", drf.save, name="draft-save"),
    # Chartes : signature en ligne
    path("api/chartes/sur-place/", chx.on_site, name="charter-on-site"),
    path("api/chartes/sur-place/qr.png", chx.on_site_qr, name="charter-on-site-qr"),
    path("api/chartes/<str:token>/", chx.detail, name="charter-detail"),
    path("api/chartes/<str:token>/lecture.pdf", chx.reading_pdf, name="charter-reading"),
    path("api/chartes/<str:token>/signee.pdf", chx.signed_pdf, name="charter-signed"),
    path("api/chartes/<str:token>/signer/", chx.sign, name="charter-sign"),
    path("api/chartes/<str:token>/refuser/", chx.refuse, name="charter-refuse"),
    path("api/chartes/<str:token>/papier/", chx.paper, name="charter-paper"),
    path("api/chartes/<str:token>/nouveau-lien/", chx.renew, name="charter-renew"),
    path("api/coordination/chartes/", chx.board, name="coord-charters"),
    # Facturation : factures, paiements, reçus (Coordination et rôle Finance) ; page publique de la facture
    path("api/coordination/facturation/", bil.board, name="billing"),
    path("api/coordination/facturation/export.csv", bil.export, name="billing-export"),
    path("api/coordination/facturation/journal/", bil.journal, name="billing-journal"),
    path("api/coordination/facturation/factures/<int:pk>/", bil.invoice_detail, name="billing-invoice"),
    path("api/coordination/facturation/factures/<int:pk>/<str:action>/", bil.invoice_action, name="billing-invoice-action"),
    path("api/coordination/facturation/paiements/<int:pk>/rembourser/", bil.payment_refund, name="billing-refund"),
    path("api/coordination/facturation/paiements/<int:pk>/<str:action>/", bil.payment_check, name="billing-payment-check"),
    path("api/coordination/facturation/recus/<int:pk>/<str:action>/", bil.receipt_action, name="billing-receipt-action"),
    path("api/coordination/facturation/fichier/<str:kind>/<int:pk>/", bil.staff_file, name="billing-file"),
    path("api/factures/<str:token>/", bil.public_invoice, name="invoice-public"),
    path("api/factures/<str:token>/facture.pdf", bil.public_file, name="invoice-public-pdf"),
    path("api/factures/<str:token>/declarer/", bil.public_declare, name="invoice-public-declare"),
    path("api/factures/<str:token>/recus/<str:number>.pdf", bil.public_file, name="invoice-public-receipt"),
    path("api/coordination/chartes/<int:pk>/fichier/<str:which>/", chx.file, name="coord-charter-file"),
    path("api/coordination/chartes/<int:pk>/<str:name>/", chx.action, name="coord-charter-action"),
    path("api/brouillons/<str:token>/", drf.load, name="draft-load"),
    path("api/coordination/business-connect/", bcx.board, name="coord-bc"),
    path("api/coordination/business-connect/meetings/", bcx.meeting_create, name="coord-bc-create"),
    path("api/coordination/business-connect/meetings/<int:pk>/confirm/", bcx.meeting_confirm, name="coord-bc-confirm"),
    path("api/coordination/business-connect/meetings/<int:pk>/release/", bcx.meeting_release, name="coord-bc-release"),
    path("api/coordination/business-connect/agenda/<int:pk>/", bcx.agenda, name="coord-bc-agenda"),
    path("api/coordination/checkin/stats/", bd.checkin_stats, name="coord-checkin-stats"),
    path("api/coordination/badges/print/", bd.print_list, name="coord-badges-print"),
    path("api/coordination/badges/printed/", bd.print_done, name="coord-badges-printed"),
    path("api/coordination/badges/qr.zip", bd.qr_archive, name="coord-badges-zip"),
    path("api/coordination/message-participants/", ann.board, name="coord-announce"),
    path("api/coordination/message-participants/inscrits.xlsx", ann.export_xlsx, name="coord-announce-xlsx"),
    path("api/coordination/message-participants/<int:pk>/<str:name>/", ann.action, name="coord-announce-action"),
    path("api/coordination/campaigns/", cp.overview, name="coord-campaigns"),
    path("api/coordination/campaigns/new/", cp.campaign_create, name="coord-campaign-create"),
    path("api/coordination/campaigns/preview/", cp.campaign_preview, name="coord-campaign-preview"),
    path("api/coordination/campaigns/contacts/", cp.contacts, name="coord-campaign-contacts"),
    path("api/coordination/campaigns/contacts/import/", cp.contacts_import, name="coord-campaign-import"),
    path("api/coordination/campaigns/contacts/<int:pk>/remove/", cp.contact_toggle, name="coord-campaign-contact-remove"),
    path("api/coordination/campaigns/<int:pk>/", cp.campaign_update, name="coord-campaign-update"),
    path("api/coordination/campaigns/<int:pk>/<str:action>/", cp.campaign_action, name="coord-campaign-action"),
    path("api/unsubscribe/<uuid:token>/", cp.unsubscribe, name="campaign-unsubscribe"),
    # Suivi des dossiers du Grand Week-End sans compte (lien personnel temporaire)
    path("api/suivi/", sv.request_link, name="suivi-request"),
    path("api/suivi/<str:token>/", sv.tracking, name="suivi"),
    path("api/suivi/<str:token>/<slug:kind>/<int:pk>/annuler/", sv.cancel, name="suivi-cancel"),
    path("api/suivi/<str:token>/<slug:kind>/<int:pk>/completer/", sv.complete, name="suivi-complete"),
    path("api/coordination/csrf/", co.csrf, name="coord-csrf"),
    path("api/coordination/login/", co.LoginView.as_view(), name="coord-login"),
    path("api/coordination/logout/", co.logout_view, name="coord-logout"),
    path("api/coordination/me/", co.me, name="coord-me"),
    path("api/coordination/summary/", co.summary, name="coord-summary"),
    path("api/coordination/queue/<str:kind>/", co.queue, name="coord-queue"),
    path("api/coordination/queue/<str:kind>/<int:pk>/<str:action>/", co.queue_action, name="coord-queue-action"),
    path("api/coordination/content/", co.content, name="coord-content"),
    path("api/coordination/content/<str:kind>/<int:pk>/<str:action>/", co.content_action, name="coord-content-action")
    ]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
