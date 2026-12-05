from django.contrib import admin

from .models import Invoice, Log, Payment, Receipt, Sequence


class ReadOnly(admin.ModelAdmin):
    """Consultation seule : factures, paiements et reçus s'émettent depuis l'Espace Coordination (onglet Facturation),
    pour garantir la numérotation sans trou, les reçus et le journal."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Sequence)
class SequenceAdmin(admin.ModelAdmin):
    """Séries : ne modifier le dernier numéro qu'à la mise en service, d'après la dernière facture émise hors du site."""
    list_display = ("name", "last")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        # Une fois la première facture émise par le site, la série n'est plus modifiable (aucun trou, aucun doublon).
        return not Invoice.objects.exists()


@admin.register(Invoice)
class InvoiceAdmin(ReadOnly):
    list_display = ("display_number", "kind", "payer_name", "object", "amount_fcfa", "status", "issued_at")
    list_filter = ("status", "kind")
    search_fields = ("payer_name", "payer_email", "payer_organization", "dossier_ref", "object")


@admin.register(Payment)
class PaymentAdmin(ReadOnly):
    list_display = ("invoice", "amount_fcfa", "method", "status", "transaction_ref", "paid_on")
    list_filter = ("status", "method")


@admin.register(Receipt)
class ReceiptAdmin(ReadOnly):
    list_display = ("number", "kind", "amount_fcfa", "payer_name", "method", "final", "issued_at")
    list_filter = ("kind",)


@admin.register(Log)
class LogAdmin(ReadOnly):
    list_display = ("at", "user", "action", "detail")

    def has_module_permission(self, request):  # journal réservé au rôle Finance (et à l'administrateur technique)
        return bool(request.user.is_superuser)
