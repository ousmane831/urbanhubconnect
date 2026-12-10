from django.db import models


def _private_storage():
    from apps.documents.models import private_storage
    return private_storage()


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField("créé le", auto_now_add=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        abstract = True


class PublishableModel(TimeStampedModel):
    is_published = models.BooleanField("publié", default=False, db_index=True)

    class Meta:
        abstract = True


class SiteSettings(models.Model):
    """Singleton : paramètres globaux éditables dans l'admin."""
    site_name = models.CharField(max_length=120, default="Urban Hub Connect")
    phone = models.CharField(max_length=30, default="+221 78 309 56 56")
    whatsapp = models.CharField(max_length=30, default="221783095656", help_text="Format international sans +")
    email = models.EmailField(default="infos@urbanhubconnect.com")
    address = models.CharField(max_length=255, default="SD City, Villa 115, Pôle urbain de Diamniadio")
    linkedin = models.URLField(blank=True)
    facebook = models.URLField(blank=True)
    instagram = models.URLField(blank=True)
    footer_text = models.CharField(max_length=255, default="Association en cours de constitution · Initiative portée par M'ma Conciergerie")
    legal_information = models.TextField("mentions légales", blank=True, help_text="[à compléter]")
    privacy_policy = models.TextField("confidentialité", blank=True, help_text="[à compléter]")
    show_membership_fees = models.BooleanField("afficher les montants de cotisation", default=False,
                                               help_text="À cocher une fois les montants confirmés par l'Assemblée générale.")
    moderate_opportunities = models.BooleanField("valider les annonces avant publication", default=True,
                                                 help_text="Décocher pour publier les annonces Urban Opportunities immédiatement.")
    moderate_opportunities = models.BooleanField("valider les annonces avant publication", default=True,
                                                 help_text="Décocher pour publier les annonces Urban Opportunities immédiatement.")
    planting_seats = models.PositiveIntegerField("places dans le convoi du reboisement", null=True, blank=True,
                                                 help_text="Grand Week-End du Pôle : nombre maximal d'inscrits au reboisement. Vide = pas de limite.")
    gwe_capacity = models.PositiveIntegerField(
        "jauge du Grand Week-End", null=True, blank=True,
        help_text="Nombre maximal d'inscriptions confirmées. Au-delà, les nouvelles inscriptions passent en liste d'attente, "
                  "sans badge. Vide = pas de limite.")
    gala_ticket_url = models.URLField(
        "lien officiel de la billetterie du Gala", blank=True,
        help_text="Billetterie commune avec The Ground. Vide : le site propose seulement une demande d'information (aucun achat).")
    reminder_enabled = models.BooleanField(
        "envoyer le rappel pratique du Grand Week-End", default=False,
        help_text="Un seul rappel par personne et par édition, aux inscriptions confirmées (envoi par lots, toutes les 15 minutes).")
    reminder_text = models.TextField(
        "informations pratiques du rappel", blank=True,
        help_text="Seules les informations pratiques approuvées (accès, accueil…). Le lieu, les dates et le badge sont ajoutés automatiquement.")
    # Report du Grand Week-End : bandeau sur tout le site, page de l'événement, accueil, badge et e-mails ; rappel suspendu.
    gwe_postponed = models.BooleanField(
        "Grand Week-End reporté", default=False,
        help_text="Affiche l'annonce du report sur le site, retire le compte à rebours, remplace les dates du badge et suspend le rappel.")
    gwe_postponed_label = models.CharField(
        "report : nouvelle période", max_length=120, default="Reporté au mois de mars 2027",
        help_text="Affiché à la place des dates (bandeau, page de l'événement, badge). Ex. « Reporté au 20 et 21 mars 2027 ».")
    gwe_postponed_text = models.TextField(
        "report : message", default="La nouvelle date vous sera communiquée prochainement. Votre inscription est conservée : "
                                     "vous n'avez aucune démarche à faire.")
    charter_countersign_name = models.CharField("Chartes : nom du signataire pour le réseau", max_length=150, blank=True)
    charter_countersign_title = models.CharField("Chartes : qualité du signataire pour le réseau", max_length=150, blank=True)
    charter_countersign_image = models.ImageField("Chartes : signature du réseau (image)", upload_to="settings/", blank=True,
                                                  storage=_private_storage,
                                                  help_text="Signature numérique fournie par la Coordination, apposée à la contre-signature.")
    billing_issuer = models.TextField(
        "factures : émetteur et mentions légales", blank=True,
        help_text="Nom de la structure porteuse, adresse, NINEA, RCCM… : repris sur chaque facture et chaque reçu.")
    billing_bank_details = models.TextField("factures : coordonnées bancaires (RIB)", blank=True)
    billing_mobile_number = models.CharField(
        "factures : numéro Wave et Orange Money", max_length=30, default="+221 78 309 56 56",
        help_text="Numéro auquel les payeurs envoient les paiements Wave et Orange Money.")
    online_payment_enabled = models.BooleanField(
        "paiement en ligne Orange Money / Wave activé", default=False,
        help_text="À cocher seulement quand le prestataire de paiement est branché et testé. Sinon, le bouton « Payer » est masqué.")
    billing_recap_sent_on = models.DateField(null=True, blank=True, editable=False)
    payment_instructions = models.TextField("modalités de paiement de la cotisation", blank=True,
                                            help_text="Texte envoyé avec le bulletin d'adhésion (virement, Wave, Orange Money…).")

    class Meta:
        verbose_name = verbose_name_plural = "Paramètres du site"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


class PageContent(PublishableModel):
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    meta_title = models.CharField(max_length=70, blank=True)
    meta_description = models.CharField(max_length=160, blank=True)
    content = models.TextField(blank=True)

    def __str__(self):
        return self.title


class Taxonomy(models.Model):
    """Base des listes administrables (collèges, secteurs, commissions, catégories…)."""
    name = models.CharField("nom", max_length=120, unique=True)
    slug = models.SlugField(unique=True, blank=True)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField("ordre d'affichage", default=0)
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        abstract = True
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            from .utils import unique_slugify
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)


class SubmissionStatus(models.TextChoices):
    """États d'un dossier (cahier des charges du 20 novembre 2026). Une inscription au Grand Week-End confirmée est « accepted »."""
    PENDING = "pending", "Reçue"
    REVIEWING = "reviewing", "En cours d'examen"
    INCOMPLETE = "incomplete", "À compléter"
    WAITLIST = "waitlist", "En liste d'attente"
    ACCEPTED = "accepted", "Acceptée"
    REJECTED = "rejected", "Refusée"
    CANCELLED = "cancelled", "Annulée"


class Submission(TimeStampedModel):
    """Base des demandes reçues via les formulaires publics (traitées par la Coordination)."""
    status = models.CharField("statut", max_length=10, choices=SubmissionStatus.choices,
                              default=SubmissionStatus.PENDING, db_index=True)
    internal_notes = models.TextField("notes internes", blank=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]


class ActionItem(Taxonomy):
    """Programmes, cercles et outils du réseau (page « Nos actions »), modifiables dans l'admin."""
    class Kind(models.TextChoices):
        PROGRAMME = "programme", "Programme"
        CERCLE = "cercle", "Cercle"
        OUTIL = "outil", "Outil du réseau"

    kind = models.CharField("type", max_length=10, choices=Kind.choices, db_index=True)
    link = models.CharField("lien", max_length=200, blank=True, help_text="Page du site (ex. /annuaire) ou adresse web complète.")

    class Meta(Taxonomy.Meta):
        ordering = ["kind", "display_order", "name"]
        verbose_name, verbose_name_plural = "programme, cercle ou outil", "programmes, cercles et outils"


class FormDraft(models.Model):
    """Brouillon « Enregistrer et reprendre plus tard » d'un dossier long : il n'est pas déposé et expire après 30 jours.
    Les pièces jointes ne sont pas conservées."""
    token = models.CharField(max_length=32, unique=True)
    form = models.CharField(max_length=30)
    email = models.EmailField()
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name, verbose_name_plural = "brouillon de dossier", "brouillons de dossiers"


class SubmissionReceipt(models.Model):
    """Empreinte de chaque envoi de formulaire public : un double clic ou une relance après coupure réseau
    (même formulaire, mêmes données, dans les 10 minutes) ne crée ni deuxième dossier, ni deuxième e-mail.
    La contrainte d'unicité tient même avec plusieurs processus serveur."""
    key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name, verbose_name_plural = "empreinte d'envoi", "empreintes d'envoi"


class ParticipantMessage(models.Model):
    """Message envoyé une fois à toutes les adresses des dossiers du Grand Week-End (ex. report de l'événement)."""
    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        SENDING = "sending", "Envoi en cours"
        DONE = "done", "Envoyé"

    subject = models.CharField("objet", max_length=200)
    body = models.TextField("message")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey("users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    test_sent_at = models.DateTimeField("test envoyé le", null=True, blank=True)
    started_at = models.DateTimeField("envoi lancé le", null=True, blank=True)
    finished_at = models.DateTimeField("envoi terminé le", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name, verbose_name_plural = "message aux participants", "messages aux participants"

    def __str__(self):
        return self.subject


class MessageDelivery(models.Model):
    """Un destinataire d'un message aux participants : une seule ligne (donc un seul e-mail) par adresse."""
    message = models.ForeignKey(ParticipantMessage, on_delete=models.CASCADE, related_name="deliveries")
    email = models.EmailField()
    name = models.CharField(max_length=150, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "email"], name="one_delivery_per_address")]
        verbose_name, verbose_name_plural = "envoi d'un message aux participants", "envois de messages aux participants"
