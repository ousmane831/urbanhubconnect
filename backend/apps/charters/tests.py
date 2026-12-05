"""Chartes (cahier des charges du 5 décembre 2026) : envoi automatique unique, signature en ligne, PDF signé avec empreinte,
relance unique, expiration et renouvellement, refus, version papier, contre-signature, signature sur place, badges."""
from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.charters import services
from apps.charters.models import CharterSignature as Sig
from apps.core.models import SiteSettings
from apps.events.models import EventRequest, GuestQuota, StandRequest, VolunteerApplication
from apps.press.models import PressAccreditation
from apps.users.models import User

PW = "Mot-de-passe-123"
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


class Base(APITestCase):
    def setUp(self):
        call_command("seed_initial_data", stdout=StringIO())
        mail.outbox.clear()

    def staff(self):
        User.objects.create_user("boss", "b@x.org", PW, role=User.Role.COORDINATION)
        c = APIClient()
        c.post("/api/coordination/login/", {"username": "boss", "password": PW}, format="json")
        return c

    def sign(self, sig, **kw):
        data = {"name": "Awa Ndiaye", "organization": "Sen Agro", "function": "Directrice", "accepted": True, "signature_image": PNG, **kw}
        return self.client.post(f"/api/chartes/{sig.token}/signer/", data, format="json")


class SendAndSignTests(Base):
    def test_volunteer_retained_gets_the_charter_once_then_a_badge_after_signing(self):
        v = VolunteerApplication.objects.create(name="Awa Ndiaye", email="v@x.org", phone="77", accept_charter=True)
        c = self.staff()
        r = c.post(f"/api/coordination/queue/volunteers/{v.pk}/accept/", {}, format="json")
        self.assertIn("Charte envoyée", r.json()["detail"])
        sig = Sig.objects.get()
        self.assertEqual((sig.version.kind, sig.status, sig.source), ("volunteer", "sent", "volunteer"))
        charter_mail = next(m for m in mail.outbox if "à signer en ligne" in m.subject)
        self.assertIn(f"/charte/{sig.token}", charter_mail.body)
        self.assertTrue(charter_mail.attachments[0][1].startswith(b"%PDF"))  # PDF de lecture joint
        # une seule fois par dossier et par version
        self.assertEqual(services.request("volunteer", "v@x.org", source="volunteer", dossier_id=v.pk).pk, sig.pk)
        self.assertEqual(Sig.objects.count(), 1)
        self.assertFalse(EventRequest.objects.exists())  # pas de badge avant la signature

        page = self.client.get(f"/api/chartes/{sig.token}/").json()
        self.assertEqual((page["kind"], page["status"]), ("volunteer", "sent"))
        self.assertIn("briefing", page["body"])
        missing = self.client.post(f"/api/chartes/{sig.token}/signer/", {"name": "Awa"}, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("accepted", missing.json())
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            ok = self.sign(sig)
        self.assertEqual(ok.status_code, 200, ok.content)
        sig.refresh_from_db()
        self.assertEqual(sig.status, "signed")
        self.assertEqual(len(sig.fingerprint), 64)
        self.assertTrue(sig.signed_pdf.open("rb").read().startswith(b"%PDF"))
        signed_mail = next(m for m in mail.outbox if "signée" in m.subject)
        self.assertIn("Merci : votre Charte est signée", signed_mail.body)
        self.assertTrue(signed_mail.bcc)  # copie à la Coordination
        badge = EventRequest.objects.get(email="v@x.org")
        self.assertEqual((badge.badge_category, badge.status), ("volunteer", "accepted"))
        self.assertEqual(self.sign(sig).status_code, 200)  # double clic : rien de nouveau
        self.assertEqual(EventRequest.objects.count(), 1)

    def test_membership_partnership_and_stand_get_the_network_charter(self):
        st = StandRequest.objects.create(space="village", structure="GIE", commune="Bambilor", products="Jus", manager="Moussa",
                                         email="s@x.org", phone="77", team_size=2)
        self.staff().post(f"/api/coordination/queue/stands/{st.pk}/accept/", {}, format="json")
        sig = Sig.objects.get(source="stand")
        self.assertEqual(sig.version.kind, "network")
        q = GuestQuota.objects.get()
        self.assertEqual((q.kind, q.quota, q.holder_email), ("exhibitor", 2, "s@x.org"))


class LifecycleTests(Base):
    def test_one_reminder_after_five_days_then_expiry_and_renewal(self):
        sig = services.request("network", "a@x.org", "Awa", source="manuel")
        Sig.objects.filter(pk=sig.pk).update(sent_at=timezone.now() - timedelta(days=6))
        mail.outbox.clear()
        self.assertEqual(services.remind_and_expire(), (1, 0))
        self.assertEqual(services.remind_and_expire(), (0, 0))  # une seule relance
        Sig.objects.filter(pk=sig.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(services.remind_and_expire()[1], 1)
        sig.refresh_from_db()
        self.assertEqual(self.client.get(f"/api/chartes/{sig.token}/").json()["status"], "expired")
        self.assertEqual(self.sign(sig).status_code, 400)
        mail.outbox.clear()
        self.client.post(f"/api/chartes/{sig.token}/nouveau-lien/")
        new = Sig.objects.get(pk=sig.pk)
        self.assertNotEqual(new.token, sig.token)
        self.assertEqual(new.status, "sent")
        self.assertIn(new.token, mail.outbox[-1].body)

    def test_refusal_stops_reminders(self):
        sig = services.request("network", "a@x.org", source="manuel")
        self.client.post(f"/api/chartes/{sig.token}/refuser/")
        Sig.objects.filter(pk=sig.pk).update(sent_at=timezone.now() - timedelta(days=6))
        mail.outbox.clear()
        self.assertEqual(services.remind_and_expire(), (0, 0))
        self.assertEqual(Sig.objects.get(pk=sig.pk).status, "refused")

    def test_paper_version_validated_by_the_coordination(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        sig = services.request("network", "a@x.org", "Awa", source="manuel")
        bad = self.client.post(f"/api/chartes/{sig.token}/papier/", {"file": SimpleUploadedFile("x.txt", b"x", "text/plain")})
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post(f"/api/chartes/{sig.token}/papier/", {"file": SimpleUploadedFile("charte.pdf", b"%PDF-1.4 x", "application/pdf")})
        self.assertEqual(ok.status_code, 200, ok.content)
        c = self.staff()
        self.assertEqual(c.get("/api/coordination/chartes/").json()["counts"]["paper"], 1)
        r = c.post(f"/api/coordination/chartes/{sig.pk}/validate_paper/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Sig.objects.get(pk=sig.pk).status, "signed")

    def test_countersignature_needs_the_network_signatory(self):
        sig = services.request("network", "a@x.org", "Awa", source="manuel")
        with self.captureOnCommitCallbacks(execute=True):
            self.sign(sig)
        c = self.staff()
        self.assertEqual(c.post(f"/api/coordination/chartes/{sig.pk}/countersign/").status_code, 400)
        SiteSettings.objects.update_or_create(pk=1, defaults={"charter_countersign_name": "Ousmane Diouf", "charter_countersign_title": "Coordinateur"})
        mail.outbox.clear()
        self.assertEqual(c.post(f"/api/coordination/chartes/{sig.pk}/countersign/").status_code, 200)
        sig.refresh_from_db()
        self.assertTrue(sig.countersigned_at)
        self.assertIn("contre-signée", mail.outbox[-1].subject)


class OnSiteTests(Base):
    def test_sign_on_site_from_a_phone(self):
        self.assertEqual(self.client.get("/api/chartes/sur-place/qr.png")["Content-Type"], "image/png")
        self.assertEqual(self.client.post("/api/chartes/sur-place/", {"name": "Awa"}, format="json").status_code, 400)
        token = self.client.post("/api/chartes/sur-place/", {"name": "Awa Ndiaye", "email": "a@x.org", "organization": "DGPU"},
                                 format="json").json()["token"]
        sig = Sig.objects.get(token=token)
        self.assertEqual((sig.source, sig.version.kind), ("accueil", "network"))
        page = self.client.get(f"/api/chartes/{token}/").json()
        self.assertIn("ne remplace pas le bulletin", page["mention"])
        self.assertEqual(self.sign(sig).status_code, 200)


class AcceptanceBadgeTests(Base):
    def test_press_badge_after_validation_and_delegation_guests_link(self):
        p = PressAccreditation.objects.create(request_type="institution", media="Ministère", name="Référent", phone="77",
                                              email="r@x.org", guests="Invité 1\nInvité 2")
        self.staff().post(f"/api/coordination/queue/accreditations/{p.pk}/accept/", {}, format="json")
        badge = EventRequest.objects.get(email="r@x.org")
        self.assertEqual((badge.badge_category, badge.status, badge.gala_access), ("institution", "accepted", False))
        q = GuestQuota.objects.get()
        self.assertEqual((q.kind, q.quota), ("delegation", 2))
