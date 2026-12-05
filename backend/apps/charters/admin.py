from django.contrib import admin

from .models import CharterSignature, CharterVersion


@admin.register(CharterVersion)
class CharterVersionAdmin(admin.ModelAdmin):
    """Textes des Chartes. Pour une modification importante, créez une nouvelle version (ex. 1.1) et cochez « en vigueur » :
    les Chartes déjà signées gardent leur version."""
    list_display = ("__str__", "published_on", "is_current")
    list_filter = ("kind", "is_current")


@admin.register(CharterSignature)
class CharterSignatureAdmin(admin.ModelAdmin):
    """Consultation : les envois, relances, validations papier et contre-signatures se font depuis l'Espace Coordination."""
    list_display = ("reference", "version", "signer_name", "name", "email", "status", "sent_at", "signed_at", "countersigned_at")
    list_filter = ("status", "version", "source")
    search_fields = ("email", "name", "signer_name", "organization", "signer_organization")
    readonly_fields = [f.name for f in CharterSignature._meta.fields]

    def has_add_permission(self, request):
        return False

    @admin.display(description="référence")
    def reference(self, obj):
        return obj.reference
