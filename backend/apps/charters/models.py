"""Chartes du réseau et du bénévole : textes versionnés, envoi automatique et signature en ligne
(cahier des charges du 5 décembre 2026)."""
from django.conf import settings
from django.db import models

from apps.documents.models import private_storage

MENTION = ("La signature de la Charte ne remplace pas le bulletin d'adhésion et ne vaut ni admission, "
           "ni attribution du statut de membre fondateur.")


class Kind(models.TextChoices):
    NETWORK = "network", "Charte du réseau"
    VOLUNTEER = "volunteer", "Charte du bénévole"


class CharterVersion(models.Model):
    """Texte d'une Charte, numéroté et daté. La version signée reste attachée à chaque signature."""
    kind = models.CharField("Charte", max_length=10, choices=Kind.choices)
    version = models.CharField("version", max_length=10, help_text="Ex. 1.0")
    title = models.CharField("titre", max_length=200)
    subtitle = models.CharField("sous-titre", max_length=255, blank=True)
    body = models.TextField("texte", help_text="Un paragraphe par ligne vide. « ## Titre » pour un intertitre, « - » pour une puce.")
    signature_formula = models.CharField("formule de signature", max_length=400)
    published_on = models.DateField("datée du")
    is_current = models.BooleanField("version en vigueur", default=False,
                                     help_text="La version en vigueur est celle envoyée aux nouveaux signataires.")

    class Meta:
        ordering = ["kind", "-published_on"]
        unique_together = [("kind", "version")]
        verbose_name, verbose_name_plural = "texte de Charte", "textes des Chartes"

    def __str__(self):
        return f"{self.get_kind_display()}, version {self.version}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_current:  # une seule version en vigueur par Charte
            CharterVersion.objects.filter(kind=self.kind).exclude(pk=self.pk).update(is_current=False)


class CharterSignature(models.Model):
    """Demande de signature d'une Charte (une par dossier et par version), puis sa preuve : texte signé, identité saisie,
    horodatage et empreinte d'intégrité, sans données superflues."""
    class Status(models.TextChoices):
        TO_SIGN = "to_sign", "À signer"
        SENT = "sent", "Envoyée"
        PAPER = "paper", "Version papier à valider"
        SIGNED = "signed", "Signée"
        REFUSED = "refused", "Refusée"
        EXPIRED = "expired", "Expirée"

    version = models.ForeignKey(CharterVersion, on_delete=models.PROTECT, related_name="signatures", verbose_name="texte")
    status = models.CharField("état", max_length=8, choices=Status.choices, default=Status.TO_SIGN, db_index=True)
    token = models.CharField(max_length=32, unique=True, editable=False)
    email = models.EmailField()
    name = models.CharField("nom prévu", max_length=150, blank=True)
    organization = models.CharField("organisation prévue", max_length=200, blank=True)
    # Dossier d'origine (adhésion, partenariat, stand, bénévole) ; vide pour une signature sur place ou manuelle
    source = models.CharField("origine", max_length=20, blank=True)
    dossier_id = models.PositiveIntegerField(null=True, blank=True)
    sent_at = models.DateTimeField("envoyée le", null=True, blank=True)
    expires_at = models.DateTimeField("lien valable jusqu'au", null=True, blank=True)
    reminded_at = models.DateTimeField("relancée le", null=True, blank=True)
    # Signature
    signed_at = models.DateTimeField("signée le", null=True, blank=True)
    signer_name = models.CharField("signataire", max_length=150, blank=True)
    signer_organization = models.CharField("organisation", max_length=200, blank=True)
    signer_function = models.CharField("fonction", max_length=150, blank=True)
    signer_college = models.CharField("collège", max_length=150, blank=True)
    signature_image = models.TextField("signature tracée (PNG)", blank=True, editable=False)
    signature_typed = models.CharField("nom saisi comme signature", max_length=150, blank=True)
    fingerprint = models.CharField("empreinte d'intégrité (SHA-256)", max_length=64, blank=True, editable=False)
    signed_pdf = models.FileField(upload_to="charters/", storage=private_storage, blank=True)
    paper_file = models.FileField("version papier déposée", upload_to="charters/paper/", storage=private_storage, blank=True)
    refused_at = models.DateTimeField(null=True, blank=True)
    countersigned_at = models.DateTimeField("contre-signée le", null=True, blank=True)
    countersigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name, verbose_name_plural = "signature de Charte", "signatures de Chartes"
        constraints = [models.UniqueConstraint(fields=["source", "dossier_id", "version"], name="une_charte_par_dossier_et_version",
                                               condition=models.Q(dossier_id__isnull=False))]

    def __str__(self):
        return f"{self.version} · {self.signer_name or self.name or self.email} · {self.get_status_display()}"

    @property
    def reference(self):
        return f"CH-{self.pk:05d}"
