"""Message aux participants (report du Grand Week-End) : destinataires dédoublonnés, test obligatoire, envoi par lots unique."""
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from rest_framework.test import APIClient, APITestCase

from apps.core import announcements
from apps.core.models import MessageDelivery, ParticipantMessage
from apps.events.models import EventRequest, GalaRequest, GuestQuota
from apps.users.models import User

PW = "Mot-de-passe-123"
URL = "/api/coordination/message-participants/"


class MessageParticipantsTests(APITestCase):
    def setUp(self):
        call_command("seed_initial_data", stdout=StringIO())
        EventRequest.objects.create(kind="registration", name="Awa Ndiaye", email="awa@x.org", status="accepted")
        EventRequest.objects.create(kind="registration", name="Awa N.", email="AWA@x.org ", status="waitlist")  # même adresse
        EventRequest.objects.create(kind="registration", name="Refusé", email="non@x.org", status="rejected")
        EventRequest.objects.create(kind="registration", name="Annulé", email="annule@x.org", status="cancelled")
        EventRequest.objects.create(kind="host_afterwork", name="Autre", email="afterwork@x.org")  # hors Grand Week-End
        GalaRequest.objects.create(name="Moussa", email="gala@x.org", interest="table", seats=2)
        GuestQuota.objects.create(kind="partner", holder_name="Fatou", holder_email="partenaire@x.org", quota=3)
        mail.outbox.clear()

    def login(self, role=User.Role.COORDINATION, username="boss"):
        User.objects.create_user(username, f"{username}@x.org", PW, role=role, first_name="Coord")
        c = APIClient()
        c.post("/api/coordination/login/", {"username": username, "password": PW}, format="json")
        return c

    def test_recipients_are_deduplicated_and_exclude_refused(self):
        self.assertEqual(announcements.recipients(),
                         {"awa@x.org": "Awa Ndiaye", "gala@x.org": "Moussa", "partenaire@x.org": "Fatou"})

    def test_reserved_to_the_coordination(self):
        self.assertEqual(self.login(User.Role.ACCUEIL, "accueil").get(URL).status_code, 403)
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_test_first_then_one_email_per_address(self):
        c = self.login()
        board = c.get(URL).json()
        self.assertEqual(board["recipients"], 3)
        m = c.post(URL, {"subject": board["default_subject"], "body": board["default_body"]}, format="json").json()
        self.assertEqual(c.post(f"{URL}{m['id']}/envoyer/").status_code, 400)  # pas de test
        r = c.post(f"{URL}{m['id']}/test/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((mail.outbox[-1].to, mail.outbox[-1].subject[:7]), (["boss@x.org"], "[TEST] "))
        mail.outbox.clear()
        r = c.post(f"{URL}{m['id']}/envoyer/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["stats"]["total"], 3)
        self.assertEqual(mail.outbox, [])  # rien ne part avant le minuteur
        self.assertEqual(c.post(f"{URL}{m['id']}/modifier/", {"subject": "x", "body": "y" * 30}, format="json").status_code, 400)

        self.assertEqual(announcements.send_batch(limit=2), 2)
        self.assertEqual(announcements.send_batch(limit=2), 1)
        self.assertEqual(announcements.send_batch(), 0)  # jamais deux fois
        self.assertEqual(sorted(x.to[0] for x in mail.outbox), ["awa@x.org", "gala@x.org", "partenaire@x.org"])
        awa = next(x for x in mail.outbox if x.to == ["awa@x.org"])
        self.assertTrue(awa.body.startswith("Bonjour Awa Ndiaye,\n\nNous vous informons que le Grand Week-End du Pôle"))
        self.assertIn("/suivi#aide", awa.body)
        self.assertEqual(ParticipantMessage.objects.get().status, "done")

        # Une inscription arrivée après le lancement : « Compléter » l'ajoute, sans renvoyer aux autres
        EventRequest.objects.create(kind="registration", name="Nouveau", email="new@x.org")
        self.assertEqual(c.post(f"{URL}{m['id']}/completer/").json()["stats"], {"total": 4, "sent": 3, "failed": 0, "pending": 1})
        mail.outbox.clear()
        call_command("send_campaigns", stdout=StringIO())
        self.assertEqual([x.to for x in mail.outbox], [["new@x.org"]])

    def test_failures_are_retried_then_reported(self):
        m = ParticipantMessage.objects.create(subject="Report", body="Le Grand Week-End est reporté.", test_sent_at="2026-12-07T10:00Z")
        announcements.start(m)
        with mock.patch("apps.core.announcements.send_mail", side_effect=OSError("SMTP indisponible")):
            for _ in range(3):
                announcements.send_batch()
        m.refresh_from_db()
        self.assertEqual((m.status, announcements.stats(m)["failed"]), ("done", 3))
        self.assertEqual(MessageDelivery.objects.filter(error="SMTP indisponible").count(), 3)
        c = self.login()
        r = c.post(f"{URL}{m.pk}/relancer/").json()
        self.assertEqual((r["status"], r["stats"]["pending"]), ("sending", 3))
        self.assertEqual(announcements.send_batch(), 3)

    def test_backup_excel_is_live_and_reserved(self):
        import io
        from openpyxl import load_workbook
        self.assertEqual(self.login(User.Role.ACCUEIL, "accueil").get(f"{URL}inscrits.xlsx").status_code, 403)
        c = self.login()
        EventRequest.objects.filter(email="awa@x.org").update(organization="=HYPERLINK(\"x\")", phone="+221 77 000 00 00")
        r = c.get(f"{URL}inscrits.xlsx")
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment; filename=\"inscrits-grand-week-end-", r["Content-Disposition"])
        ws = load_workbook(io.BytesIO(r.content)).active
        rows = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(rows[0][:4], ["Référence", "Type de dossier", "Nom", "Organisation / structure"])
        names = [row[2] for row in rows[1:]]
        self.assertEqual(sorted(names), ["Awa N.", "Awa Ndiaye", "Fatou", "Moussa"])  # ni refusé, ni annulé, ni After Work
        awa = next(row for row in rows if row[2] == "Awa Ndiaye")
        self.assertEqual((awa[3], awa[6], awa[7]), ("'=HYPERLINK(\"x\")", "awa@x.org", "+221 77 000 00 00"))
        # Mise à jour automatique : une nouvelle inscription apparaît au téléchargement suivant
        EventRequest.objects.create(kind="registration", name="Nouveau", email="new@x.org")
        ws = load_workbook(io.BytesIO(c.get(f"{URL}inscrits.xlsx").content)).active
        self.assertIn("Nouveau", [row[2].value for row in ws.iter_rows(min_row=2)])
