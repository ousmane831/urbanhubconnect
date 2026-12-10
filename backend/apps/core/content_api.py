from django_filters import rest_framework as django_filters
from django.utils import timezone
from django.db.models import Q
from rest_framework import generics, serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.documents.models import Document
from apps.events.models import AwardCategory, Event, EventCategory, VolunteerMission
from apps.memberships.models import MembershipCategory
from apps.news.models import Article, ArticleCategory
from apps.partnerships.models import Partner, PartnershipTier
from apps.press.models import PressRelease
from apps.organizations.models import Commission

from .models import ActionItem, PageContent, SiteSettings

def ser(model, fields, **declared):
    meta = type("Meta", (), {"model": model, "fields": fields})
    return type(f"{model.__name__}ReadSerializer", (serializers.ModelSerializer,), {**declared, "Meta": meta})


cat = lambda: serializers.SlugRelatedField(slug_field="slug", read_only=True)
cat_name = lambda: serializers.CharField(source="category.name", read_only=True)

SiteSettingsSer = ser(SiteSettings, ["site_name", "phone", "whatsapp", "email", "address", "linkedin", "facebook",
                                     "instagram", "footer_text", "legal_information", "privacy_policy",
                                     "gwe_postponed", "gwe_postponed_label", "gwe_postponed_text"])
PageSer = ser(PageContent, ["title", "slug", "meta_title", "meta_description", "content", "updated_at"])
MembershipSer = ser(MembershipCategory, ["name", "slug", "description", "amount_fcfa", "public_listing"],
                    amount_fcfa=serializers.SerializerMethodField(),
                    get_amount_fcfa=lambda self, o: o.amount_fcfa if self.context.get("show_fees") else None)
TierSer = ser(PartnershipTier, ["name", "slug", "description", "amount_fcfa", "benefits"])
PartnerSer = ser(Partner, ["name", "logo", "website", "partnership_type"], partnership_type=serializers.StringRelatedField())
PartnerBandSer = ser(Partner, ["name", "logo", "website", "band_order", "dark_tile"])
EVENT_FIELDS = ["title", "slug", "category", "category_name", "description", "audience", "start_date", "end_date",
                "location", "image", "registration_url", "registration_opens_at", "is_featured"]
EventSer = ser(Event, EVENT_FIELDS, category=cat(), category_name=cat_name())
EventDetailSer = ser(Event, EVENT_FIELDS + ["sections"], category=cat(), category_name=cat_name(),
                     sections=serializers.SerializerMethodField(),
                     get_sections=lambda self, obj: [{"slug": s.slug, "title": s.title, "body": s.body}
                                                     for s in obj.sections.filter(is_published=True)])
ArticleSer = ser(Article, ["title", "slug", "category", "category_name", "excerpt", "content", "featured_image", "author",
                           "published_at", "meta_title", "meta_description"], category=cat(), category_name=cat_name())
DocumentSer = ser(Document, ["title", "file", "category", "description"])
PressSer = ser(PressRelease, ["title", "slug", "summary", "document", "published_at"])


class SiteSettingsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(SiteSettingsSer(SiteSettings.load()).data)


class ReadOnly(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    lookup_field = "slug"


class PageViewSet(ReadOnly):
    serializer_class = PageSer
    pagination_class = None

    def get_queryset(self):
        qs = PageContent.objects.filter(is_published=True)
        prefix = self.request.query_params.get("prefix")
        return qs.filter(slug__startswith=prefix) if prefix else qs


class EventFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(field_name="category__slug")
    upcoming = django_filters.BooleanFilter(method="filter_upcoming")

    def filter_upcoming(self, qs, name, value):
        """Un événement en cours reste « à venir » jusqu'à sa fin (bandeau d'accueil visible jusqu'au dernier jour)."""
        now = timezone.now()
        running = Q(start_date__gte=now) | Q(end_date__gte=now)
        return qs.filter(running) if value else qs.exclude(running)

    class Meta:
        model = Event
        fields = ["is_featured"]


class EventViewSet(ReadOnly):
    filterset_class = EventFilter
    search_fields = ["title", "location", "description"]

    def get_serializer_class(self):
        return EventDetailSer if self.action == "retrieve" else EventSer

    def get_queryset(self):
        return Event.objects.public().select_related("category")


class ArticleViewSet(ReadOnly):
    serializer_class = ArticleSer
    filterset_fields = {"category__slug": ["exact"]}
    search_fields = ["title", "excerpt"]

    def get_queryset(self):
        return Article.objects.public().select_related("category")


class DocumentList(generics.ListAPIView):
    permission_classes, serializer_class, pagination_class = [AllowAny], DocumentSer, None
    filterset_fields = ["category"]
    queryset = Document.objects.public()


class PressList(generics.ListAPIView):
    permission_classes, serializer_class, pagination_class = [AllowAny], PressSer, None
    queryset = PressRelease.objects.public()


class MembershipCategoryList(generics.ListAPIView):
    permission_classes, serializer_class, pagination_class = [AllowAny], MembershipSer, None
    queryset = MembershipCategory.objects.filter(is_active=True)
    def get_serializer_context(self):
        return {**super().get_serializer_context(), "show_fees": SiteSettings.load().show_membership_fees}


class TierList(generics.ListAPIView):
    permission_classes, serializer_class, pagination_class = [AllowAny], TierSer, None
    queryset = PartnershipTier.objects.filter(is_active=True)


class PartnerList(generics.ListAPIView):
    """Liste vide tant qu'aucun partenaire n'est confirmé : le front masque alors le bloc."""
    permission_classes, serializer_class, pagination_class = [AllowAny], PartnerSer, None
    queryset = Partner.objects.confirmed()


class PartnerBandList(generics.ListAPIView):
    """Bandeau « En partenariat avec » (DGPU, The Ground, M'ma Conciergerie) : logos placés dans l'admin."""
    permission_classes, serializer_class, pagination_class = [AllowAny], PartnerBandSer, None
    queryset = Partner.objects.filter(band_order__isnull=False).order_by("band_order", "name")


TaxonomySer = lambda m: ser(m, ["name", "slug", "description"])


def taxonomy_list(model, extra=()):
    fields = ["name", "slug", "description", *extra]
    return type(f"{model.__name__}List", (generics.ListAPIView,), {
        "permission_classes": [AllowAny], "pagination_class": None,
        "serializer_class": ser(model, fields), "queryset": model.objects.filter(is_active=True)}).as_view()


EventCategoryList = taxonomy_list(EventCategory)
ArticleCategoryList = taxonomy_list(ArticleCategory)
@api_view(["GET"])
@permission_classes([AllowAny])
def AwardCategoryList(request):
    """Catégories des Awards avec leur état au jour du dépôt (ouverte jusqu'au…, ou close)."""
    return Response([{"name": c.name, "slug": c.slug, "description": c.description, "criteria": c.criteria,
                      "closes_on": c.closes_on.isoformat() if c.closes_on else None, "is_open": c.is_open()}
                     for c in AwardCategory.objects.filter(is_active=True).order_by("display_order", "name")])
VolunteerMissionList = taxonomy_list(VolunteerMission)


ActionItemSer = ser(ActionItem, ["name", "slug", "description", "link"])
CommissionActionSer = ser(Commission, ["name", "slug", "description", "actions"])


class ActionsView(APIView):
    """Page « Nos actions » : commissions, programmes, cercles, outils et textes d'introduction."""
    permission_classes = [AllowAny]

    def get(self, request):
        items = lambda kind: ActionItemSer(ActionItem.objects.filter(kind=kind, is_active=True), many=True).data
        pages = {p.slug.removeprefix("nos-actions-"): {"title": p.title, "content": p.content}
                 for p in PageContent.objects.filter(is_published=True, slug__startswith="nos-actions-")}
        return Response({"commissions": CommissionActionSer(Commission.objects.filter(is_active=True), many=True).data,
                         "programmes": items("programme"), "cercles": items("cercle"), "outils": items("outil"), "pages": pages})