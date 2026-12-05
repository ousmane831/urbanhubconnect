"""Factures, paiements et reçus (cahier des charges du 5 décembre 2026).

Le site encaisse uniquement les sommes dues au réseau : adhésions, partenariats, stands, acomptes et soldes. Un paiement
n'est jamais demandé au dépôt d'un formulaire : il suit la validation de la Coordination et l'émission d'une facture.
Factures et reçus ont chacun une série séquentielle, sans trou ni doublon ; un reçu ne se modifie jamais."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.documents.models import private_storage


class Sequence(models.Model):
    """Compteur sans trou ni doublon (verrou en base à chaque numéro)."""
    name = models.CharField(max_length=30, unique=True)
    last = models.PositiveIntegerField("dernier numéro émis", default=0)

    class Meta:
        verbose_name, verbose_name_plural = "série de numéros", "séries de numéros"

    def __str__(self):
        return f"{self.name} : dernier n° {self.last}"


class Method(models.TextChoices):
    ORANGE = "orange_money", "Orange Money"
    WAVE = "wave", "Wave"
    TRANSFER = "virement", "Virement"
    CHEQUE = "cheque", "Chèque"
    CASH = "especes", "Espèces"


class Invoice(models.Model):
    class Kind(models.TextChoices):
        INVOICE = "invoice", "Facture"
        DEPOSIT = "deposit", "Facture d'acompte"
        BALANCE = "balance", "Facture de solde"

    class Status(models.TextChoices):
        ISSUED = "issued", "Facture émise"
        IN_PROGRESS = "in_progress", "Paiement en cours"
        PARTIAL = "partial", "Partiellement payé"
        PAID = "paid", "Payé"
        FAILED = "failed", "Échoué"
        EXPIRED = "expired", "Expiré"
        REFUNDED = "refunded", "Remboursé"
        CANCELLED = "cancelled", "Annulée"

    number = models.PositiveIntegerField("numéro", unique=True, editable=False)
    kind = models.CharField("type", max_length=8, choices=Kind.choices, default=Kind.INVOICE)
    status = models.CharField("état", max_length=12, choices=Status.choices, default=Status.ISSUED, db_index=True)
    token = models.CharField(max_length=32, unique=True, editable=False)
    dossier_ref = models.CharField("dossier lié", max_length=30, blank=True, db_index=True,
                                   help_text="Référence du dossier (adhésion UHC-…, partenariat PAR-…, stand STD-…).")
    payer_name = models.CharField("payeur", max_length=200)
    payer_organization = models.CharField("organisation", max_length=200, blank=True)
    payer_email = models.EmailField("e-mail du payeur")
    object = models.CharField("objet", max_length=255)
    amount_fcfa = models.PositiveIntegerField("montant (FCFA)")
    due_date = models.DateField("échéance", null=True, blank=True)
    related = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="linked",
                                verbose_name="facture liée (acompte ↔ solde)")
    pdf = models.FileField(upload_to="billing/invoices/", storage=private_storage, blank=True)
    issued_at = models.DateTimeField("émise le", default=timezone.now)
    sent_at = models.DateTimeField("envoyée le", null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-number"]
        verbose_name, verbose_name_plural = "facture", "factures"

    def __str__(self):
        return f"Facture n° {self.display_number} · {self.payer_name}"

    @property
    def display_number(self):
        return f"{self.number:04d}"

    def paid_fcfa(self):
        return sum(p.amount_fcfa for p in self.payments.filter(status=Payment.Status.CONFIRMED))

    def due_fcfa(self):
        return max(0, self.amount_fcfa - self.paid_fcfa())


class Payment(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "En cours"
        TO_CHECK = "to_check", "À vérifier"
        CONFIRMED = "confirmed", "Confirmé"
        FAILED = "failed", "Échoué"
        EXPIRED = "expired", "Expiré"
        REFUNDED = "refunded", "Remboursé"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments", verbose_name="facture")
    amount_fcfa = models.PositiveIntegerField("montant (FCFA)")
    method = models.CharField("mode", max_length=15, choices=Method.choices)
    status = models.CharField("état", max_length=12, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    transaction_ref = models.CharField("référence de transaction", max_length=100, blank=True)
    # Paiement en ligne (lot suivant) : référence unique chez le prestataire, pour ne jamais compter deux fois une notification
    provider_ref = models.CharField(max_length=100, unique=True, null=True, blank=True, editable=False)
    paid_on = models.DateField("date du paiement", default=timezone.localdate)
    proof = models.FileField("pièce justificative", upload_to="billing/proofs/", storage=private_storage, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name, verbose_name_plural = "paiement", "paiements"

    def __str__(self):
        return f"{self.amount_fcfa} FCFA · {self.get_method_display()} · facture {self.invoice.display_number}"


class Receipt(models.Model):
    """Reçu : un par paiement confirmé. Jamais modifié : une erreur donne un reçu rectificatif lié ; un remboursement,
    un reçu de remboursement lié au paiement d'origine."""
    class Kind(models.TextChoices):
        RECEIPT = "receipt", "Reçu de paiement"
        RECTIFICATION = "rectification", "Reçu rectificatif"
        REFUND = "refund", "Reçu de remboursement"

    number = models.CharField("numéro", max_length=20, unique=True, editable=False)
    kind = models.CharField("type", max_length=14, choices=Kind.choices, default=Kind.RECEIPT)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="receipts")
    amount_fcfa = models.IntegerField("montant (FCFA)")
    due_after_fcfa = models.PositiveIntegerField("reste à payer après ce paiement")
    final = models.BooleanField("facture soldée", default=False)
    replaces = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections",
                                 verbose_name="rectifie le reçu")
    payer_name = models.CharField(max_length=200)
    method = models.CharField(max_length=15, choices=Method.choices)
    transaction_ref = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=255, blank=True)
    pdf = models.FileField(upload_to="billing/receipts/", storage=private_storage, blank=True)
    issued_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at"]
        verbose_name, verbose_name_plural = "reçu", "reçus"

    def __str__(self):
        return f"{self.get_kind_display()} {self.number}"


class Log(models.Model):
    """Journal des opérations sensibles (consultable par le rôle Finance)."""
    at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=60)
    detail = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-at"]
        verbose_name, verbose_name_plural = "opération de facturation", "journal de facturation"
