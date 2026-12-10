"""Badges du Grand Week-End : QR code envoyé à l'inscription, scan à l'accueil, identité protégée, pas de doublon."""
from datetime import date
from io import StringIO

from django.core import mail
from django.core.management import call_command
from rest_framework.test import APIClient, APITestCase

from apps.core.models import SiteSettings, SubmissionReceipt
from apps.events import badges
from apps.events.models import CheckIn, EventRequest
from apps.users.models import User

PW = "Mot-de-passe-123"


class Base(APITestCase):
    def setUp(self):
        call_command("seed_initial_data", stdout=StringIO())

    def register(self, email="a@x.org", options=("vendredi",), **kw):
        data = {"kind": "registration", "name": "Awa Ndiaye", "organization": "Exemple SA", "email": email, "phone": "770000000",
                "options": list(options), "accept_privacy": True, **kw}
        return self.client.post("/api/event-requests/", data, format="json")

    def staff(self):
        User.objects.create_user("boss", "b@x.org", PW, role=User.Role.COORDINATION)
        c = APIClient()
        c.post("/api/coordination/login/", {"username": "boss", "password": PW}, format="json")
        return c


class RegistrationTests(Base):
    def test_registration_sends_a_badge_with_a_qr_code(self):
        SiteSettings.objects.update_or_create(pk=1, defaults={"gwe_postponed": False})  # dates d'origine
        r = self.register()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIn("badge", r.json()["detail"])
        reg = EventRequest.objects.get()
        self.assertEqual(reg.status, "accepted")  # confirmée d'office, rien à valider à la main
        self.assertTrue(reg.badge_token and reg.badge_sent_at)
        msg = mail.outbox[-1]
        self.assertEqual(msg.to, ["a@x.org"])
        self.assertIn("confirmée", msg.subject)
        self.assertIn("des 11 et 12 décembre 2026", msg.body)
        self.assertIn(f"/badge/{reg.badge_token}?cle={badges.owner_key(reg.badge_token)}", msg.body)  # lien personnel
        self.assertIn("Référence : GWE-0001", msg.body)
        self.assertIn("Aucune réponse n'est nécessaire", msg.body)
        self.assertIn("GWE-0001", r.json()["detail"])
        self.assertTrue(any(a.get_content_type() == "image/png" for a in msg.attachments))
        self.assertIn('cid:badge', msg.alternatives[0][0])
        self.assertIn("Télécharger mon badge", msg.alternatives[0][0])

    def test_scanning_the_qr_code_without_the_owner_key_shows_no_identity(self):
        self.register()
        reg = EventRequest.objects.get()
        anonymous = self.client.get(f"/api/badges/{reg.badge_token}/").json()
        self.assertFalse(anonymous["owner"])
        self.assertNotIn("name", anonymous)
        self.assertEqual(self.client.get(f"/api/badges/{reg.badge_token}/badge.png").status_code, 404)
        self.assertEqual(self.client.get(f"/api/badges/{reg.badge_token}/qr.png").status_code, 404)
        self.assertEqual(self.client.get("/api/badges/inventeAAAAAAAAAAAAAA/").status_code, 404)

    def test_the_owner_link_shows_the_badge(self):
        self.register()
        reg = EventRequest.objects.get()
        key = badges.owner_key(reg.badge_token)
        data = self.client.get(f"/api/badges/{reg.badge_token}/", {"cle": key}).json()
        self.assertEqual((data["owner"], data["name"], data["valid"], data["reference"]), (True, "Awa Ndiaye", True, "GWE-0001"))
        self.assertNotIn("email", data)
        self.assertNotIn("phone", data)
        self.assertEqual(self.client.get(f"/api/badges/{reg.badge_token}/", {"cle": "faux"}).json()["owner"], False)
        png = self.client.get(f"/api/badges/{reg.badge_token}/qr.png", {"cle": key})
        self.assertTrue(png.content.startswith(b"\x89PNG"))

    def test_resend_from_the_public_page_reveals_nothing(self):
        self.register()
        reg = EventRequest.objects.get()
        EventRequest.objects.update(badge_sent_at=None)
        mail.outbox.clear()
        known = self.client.post(f"/api/badges/{reg.badge_token}/renvoyer/").json()
        unknown = self.client.post("/api/badges/inventeAAAAAAAAAAAAAA/renvoyer/").json()
        self.assertEqual(known, unknown)  # même réponse : rien n'est révélé
        self.assertEqual([m.to for m in mail.outbox], [["a@x.org"]])
        self.client.post(f"/api/badges/{reg.badge_token}/renvoyer/")
        self.assertEqual(len(mail.outbox), 1)  # pas de second envoi dans les 10 minutes

    def test_other_requests_get_no_badge(self):
        self.client.post("/api/event-requests/", {"kind": "challenge", "name": "X", "email": "x@x.org", "message": "Ma solution",
                                                   "accept_privacy": True}, format="json")
        reg = EventRequest.objects.get()
        self.assertIsNone(reg.badge_token)
        self.assertEqual(reg.status, "pending")


class DuplicateTests(Base):
    """Double clic ou relance après coupure : un seul dossier, un seul badge, un seul e-mail."""

    def test_double_click_creates_a_single_registration(self):
        first, again = self.register(), self.register()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(again.status_code, 200)
        self.assertTrue(again.json()["duplicate"])
        self.assertEqual(EventRequest.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_same_person_later_gets_no_second_badge(self):
        self.register()
        SubmissionReceipt.objects.all().delete()  # plus tard, hors fenêtre anti-double clic
        r = self.register(name="  awa  NDIAYE ", job_title="Directrice")
        self.assertTrue(r.json()["duplicate"])
        self.assertEqual(EventRequest.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)  # badge envoyé il y a moins de 10 minutes : pas de renvoi

    def test_one_address_can_register_several_people(self):
        self.register()
        self.register(name="Moussa Fall")
        self.assertEqual(EventRequest.objects.count(), 2)
        self.assertEqual(set(EventRequest.objects.values_list("badge_number", flat=True)), {1, 2})


class CheckInTests(Base):
    def setUp(self):
        super().setUp()
        self.register(options=["samedi"])
        self.reg = EventRequest.objects.get()
        self.url = badges.badge_url(self.reg)

    def test_scan_once_per_day(self):
        c = self.staff()
        first = c.post("/api/coordination/checkin/", {"code": self.url}, format="json").json()
        self.assertEqual((first["result"], first["name"], first["reference"]), ("ok", "Awa Ndiaye", "GWE-0001"))
        again = c.post("/api/coordination/checkin/", {"code": self.reg.badge_token}, format="json").json()
        self.assertEqual(again["result"], "already")
        self.assertTrue(again["today_at"])
        badges.check_in(self.reg, today=date(2026, 12, 12))  # badge valable les deux journées
        self.assertEqual(CheckIn.objects.filter(registration=self.reg).count(), 2)

    def test_cancelled_and_unknown_badges(self):
        c = self.staff()
        self.assertEqual(c.post("/api/coordination/checkin/", {"code": "n-importe-quoi"}, format="json").json()["result"], "invalid")
        EventRequest.objects.update(status="rejected")
        self.assertEqual(c.post("/api/coordination/checkin/", {"code": self.url}, format="json").json()["result"], "cancelled")
        self.assertFalse(CheckIn.objects.exists())

    def test_manual_search_checkin_resend_and_stats(self):
        c = self.staff()
        found = c.get("/api/coordination/checkin/search/", {"q": "awa"}).json()
        self.assertEqual(found[0]["name"], "Awa Ndiaye")
        self.assertEqual(c.get("/api/coordination/checkin/search/", {"q": "GWE-0001"}).json()[0]["id"], found[0]["id"])
        self.assertEqual(c.post("/api/coordination/checkin/", {"id": found[0]["id"]}, format="json").json()["result"], "ok")
        mail.outbox.clear()
        self.assertEqual(c.post("/api/coordination/checkin/resend/", {"id": found[0]["id"]}, format="json").status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        stats = c.get("/api/coordination/checkin/stats/").json()
        self.assertEqual((stats["registered"], stats["today"]), (1, 1))

    def test_scanning_is_reserved_to_the_coordination(self):
        self.assertIn(self.client.post("/api/coordination/checkin/", {"code": self.url}, format="json").status_code, (401, 403))
        self.assertIn(self.client.get("/api/coordination/checkin/search/", {"q": "awa"}).status_code, (401, 403))
        self.assertFalse(CheckIn.objects.exists())


class PrintTests(Base):
    """Badges à imprimer : même QR code que celui envoyé par e-mail, numérotés dans l'ordre des inscriptions."""

    def test_numbers_follow_registration_order_and_job_title_is_kept(self):
        self.register("a@x.org", job_title="Directrice générale")
        self.register("b@x.org")
        a, b = EventRequest.objects.order_by("pk")
        self.assertEqual((a.badge_number, b.badge_number, a.job_title), (1, 2, "Directrice générale"))

    def test_print_list_zip_and_printed_marker(self):
        import io as _io
        import zipfile
        self.register("a@x.org", name="Awa Ndiaye", job_title="Directrice générale")
        self.register("b@x.org", name="Moussa Fall")
        self.register("c@x.org", name="Annulé")
        EventRequest.objects.filter(email="c@x.org").update(status="rejected")
        staff = self.staff()

        r = staff.get("/api/coordination/badges/print/")
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual((data["total"], data["new"]), (2, 2))
        first = data["badges"][0]
        self.assertEqual((first["number"], first["name"], first["job_title"]), (1, "Awa Ndiaye", "Directrice générale"))
        reg = EventRequest.objects.get(email="a@x.org")
        self.assertEqual(first["token"], reg.badge_token)  # le QR imprimé est celui reçu par e-mail

        z = zipfile.ZipFile(_io.BytesIO(staff.get("/api/coordination/badges/qr.zip").content))
        self.assertEqual(sorted(n for n in z.namelist() if n.startswith("qr/")), ["qr/0001-Awa-Ndiaye.png", "qr/0002-Moussa-Fall.png"])
        listing = z.read("liste-des-badges.csv").decode("utf-8-sig")
        self.assertIn("Directrice générale", listing)
        self.assertNotIn("@", listing)  # liste papier sans coordonnées

        staff.post("/api/coordination/badges/printed/", {"ids": [reg.pk]}, format="json")
        data = staff.get("/api/coordination/badges/print/?nouveaux=1").json()
        self.assertEqual(([b["name"] for b in data["badges"]], data["new"]), (["Moussa Fall"], 1))

    def test_staff_only(self):
        self.assertIn(APIClient().get("/api/coordination/badges/print/").status_code, (401, 403))
        self.assertIn(APIClient().get("/api/coordination/badges/qr.zip").status_code, (401, 403))


class BadgeImageTests(Base):
    """Le badge envoyé par e-mail est l'image qui sera imprimée (nom, fonction, organisation, QR code, numéro)."""

    def test_email_carries_the_full_badge_image_and_the_page_serves_the_same(self):
        from PIL import Image
        import io as _io
        self.register("a@x.org", job_title="Directrice générale")
        reg = EventRequest.objects.get()
        msg = mail.outbox[-1]
        attached = next(a for a in msg.attachments if getattr(a, "get_content_type", lambda: "")() == "image/png")
        png = attached.get_payload(decode=True)
        self.assertEqual(Image.open(_io.BytesIO(png)).size, (970, 1400))
        served = self.client.get(f"/api/badges/{reg.badge_token}/badge.png", {"cle": badges.owner_key(reg.badge_token)})
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served["Content-Type"], "image/png")
        self.assertEqual(served.content, png)  # identique à l'e-mail
        z = __import__("zipfile").ZipFile(_io.BytesIO(self.staff().get("/api/coordination/badges/qr.zip").content))
        self.assertIn("badges/0001-Awa-Ndiaye.png", z.namelist())
