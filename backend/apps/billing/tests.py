"""Facturation (cahier des charges du 5 décembre 2026, lot 2) : numérotation sans trou à partir de 0114, facture PDF et
e-mail, paiements manuels avec justificatif, un reçu par paiement (REC-2026-0001…), facture soldée, remboursement et
rectificatif liés, rôle Finance, export comptable, récapitulatif quotidien, page publique, adhésion reportée."""
from datetime import date
from io import StringIO

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.billing import services
from apps.billing.models import Invoice, Receipt, Sequence
from apps.core.models import SiteSettings
from apps.users.models import User

PW = "Mot-de-passe-123"
URL = "/api/coordination/facturation/"
YEAR = timezone.localdate().year


class Base(APITestCase):
    def setUp(self):
        call_command("seed_initial_data", stdout=StringIO())
        mail.outbox.clear()

    def login(self, role=User.Role.FINANCE, username="compta"):
        User.objects.create_user(username, f"{username}@x.org", PW, role=role)
        c = APIClient()
        c.post("/api/coordination/login/", {"username": username, "password": PW}, format="json")
        return c

    def invoice(self, c, **kw):
        data = {"payer_name": "Banque X", "payer_email": "p@x.org", "object": "Partenariat Officiel 2026", "amount_fcfa": "2 500 000",
                "kind": "deposit", "dossier_ref": "PAR-00012", **kw}
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(URL, data, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return Invoice.objects.get(pk=r.json()["invoice"]["id"])


class InvoiceTests(Base):
    def test_numbering_continues_after_0113_without_gap(self):
        self.assertEqual(Sequence.objects.get(name="invoice").last, 113)
        c = self.login()
        a, b = self.invoice(c), self.invoice(c, payer_email="q@x.org")
        self.assertEqual((a.display_number, b.display_number), ("0114", "0115"))
        msg = mail.outbox[0]
        self.assertIn("Votre facture n° 0114 de 2 500 000 FCFA est disponible", msg.body)
        self.assertIn("par Wave ou par Orange Money au +221 78 309 56 56 (référence : facture n° 0114)", msg.body)
        self.assertIn("par virement", msg.body)
        self.assertIn(f"/facture/{a.token}", msg.body)  # déclarer son paiement en ligne
        self.assertTrue(msg.attachments[0][1].startswith(b"%PDF"))

    def test_finance_only_and_reception_refused(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))
        agent = self.login(User.Role.ACCUEIL, "accueil")
        self.assertIn(agent.get(URL).status_code, (401, 403))
        self.assertEqual(self.login(User.Role.COORDINATION, "boss").get(URL).status_code, 200)


class PaymentTests(Base):
    def test_deposit_then_balance_one_receipt_each_and_final_receipt(self):
        c = self.login()
        inv = self.invoice(c, amount_fcfa="1000000", kind="invoice")
        url = f"{URL}factures/{inv.pk}/paiement/"
        no_proof = c.post(url, {"amount_fcfa": 500000, "method": "virement"}, format="json")
        self.assertEqual(no_proof.status_code, 400)  # référence ou pièce justificative obligatoire
        too_much = c.post(url, {"amount_fcfa": 2000000, "method": "virement", "transaction_ref": "V"}, format="json")
        self.assertEqual(c.post(url, {"amount_fcfa": 100, "method": "especes", "transaction_ref": "E"}, format="json").status_code, 400)  # non accepté
        self.assertEqual(too_much.status_code, 400)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(url, {"amount_fcfa": 500000, "method": "virement", "proof": SimpleUploadedFile("avis.pdf", b"%PDF-1.4", "application/pdf")})
        self.assertEqual(r.status_code, 200, r.content)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.due_fcfa()), ("partial", 500000))
        first = Receipt.objects.get()
        self.assertEqual((first.number, first.final, first.due_after_fcfa), (f"REC-{YEAR}-0001", False, 500000))
        self.assertIn("Nous avons bien reçu votre paiement de 500 000 FCFA pour la facture n° 0114", mail.outbox[-1].body)
        with self.captureOnCommitCallbacks(execute=True):
            c.post(url, {"amount_fcfa": 500000, "method": "wave", "transaction_ref": "WV-123"}, format="json")
        inv.refresh_from_db()
        last = Receipt.objects.order_by("number").last()
        self.assertEqual((inv.status, last.number, last.final), ("paid", f"REC-{YEAR}-0002", True))
        self.assertIn("soldée", mail.outbox[-1].body)
        self.assertEqual(c.post(url, {"amount_fcfa": 1, "method": "wave", "transaction_ref": "X"}, format="json").status_code, 400)  # déjà soldée

    def test_refund_and_rectification_are_linked_receipts(self):
        c = self.login()
        inv = self.invoice(c, amount_fcfa="250000", kind="invoice")
        with self.captureOnCommitCallbacks(execute=True):
            c.post(f"{URL}factures/{inv.pk}/paiement/", {"amount_fcfa": 250000, "method": "orange_money", "transaction_ref": "OM-1"}, format="json")
        rec = Receipt.objects.get()
        self.assertEqual(c.post(f"{URL}recus/{rec.pk}/rectifier/", {"method": "wave"}, format="json").status_code, 400)  # motif exigé
        with self.captureOnCommitCallbacks(execute=True):
            c.post(f"{URL}recus/{rec.pk}/rectifier/", {"method": "wave", "transaction_ref": "WV-9", "reason": "mauvais mode"}, format="json")
        fix = Receipt.objects.get(kind="rectification")
        self.assertEqual((fix.replaces_id, fix.method), (rec.pk, "wave"))
        rec.refresh_from_db()
        self.assertEqual(rec.method, "orange_money")  # le reçu d'origine n'est jamais modifié
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(f"{URL}paiements/{rec.payment_id}/rembourser/", {"reason": "Décision du 6/12"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        inv.refresh_from_db()
        self.assertEqual(inv.status, "refunded")
        refund = Receipt.objects.get(kind="refund")
        self.assertEqual(refund.amount_fcfa, -250000)
        numbers = sorted(Receipt.objects.values_list("number", flat=True))
        self.assertEqual(numbers, [f"REC-{YEAR}-0001", f"REC-{YEAR}-0002", f"REC-{YEAR}-0003"])  # continus

    def test_membership_invoice_payment_counts_for_the_dues(self):
        from apps.memberships.models import Membership, MembershipCategory
        cat = MembershipCategory.objects.filter(amount_fcfa__isnull=False).first()
        m = Membership.objects.create(name="Org", representative="Awa", email="m@x.org", category=cat, status=Membership.Status.ACCEPTED)
        c = self.login()
        inv = self.invoice(c, payer_email="m@x.org", amount_fcfa=str(cat.amount_fcfa), kind="invoice", dossier_ref=m.reference)
        with self.captureOnCommitCallbacks(execute=True):
            c.post(f"{URL}factures/{inv.pk}/paiement/", {"amount_fcfa": cat.amount_fcfa, "method": "wave", "transaction_ref": "WV-1"}, format="json")
        self.assertEqual(m.payments.count(), 1)


class FollowUpTests(Base):
    def test_export_journal_public_page_and_daily_recap(self):
        c = self.login()
        inv = self.invoice(c, amount_fcfa="100000", kind="invoice")
        with self.captureOnCommitCallbacks(execute=True):
            c.post(f"{URL}factures/{inv.pk}/paiement/", {"amount_fcfa": 100000, "method": "virement", "transaction_ref": "VIR-1"}, format="json")
        csv = c.get(f"{URL}export.csv").content.decode("utf-8-sig")
        self.assertIn("Date;Facture;Reçu;Type;Montant (FCFA);Mode;Référence de transaction", csv)
        self.assertIn(f"0114;REC-{YEAR}-0001", csv)
        self.assertEqual(c.get(f"{URL}journal/").status_code, 200)
        self.assertEqual(self.login(User.Role.COORDINATION, "boss").get(f"{URL}journal/").status_code, 403)  # Finance seulement
        page = self.client.get(f"/api/factures/{inv.token}/").json()
        self.assertEqual((page["number"], page["status"], page["online_payment"]), ("0114", "paid", False))
        self.assertTrue(self.client.get(f"/api/factures/{inv.token}/recus/REC-{YEAR}-0001.pdf").content.startswith(b"%PDF"))
        mail.outbox.clear()
        self.assertTrue(services.send_daily_recap(date(2026, 12, 6)))
        self.assertFalse(services.send_daily_recap(date(2026, 12, 6)))  # une fois par jour
        self.assertIn("Paiements reçus", mail.outbox[-1].body)


class DeclaredPaymentTests(Base):
    """Le payeur déclare son paiement Wave, Orange Money ou virement ; la Coordination le confirme ou le rejette."""

    def test_declare_then_confirm_sends_the_receipt(self):
        c = self.login()
        inv = self.invoice(c, amount_fcfa="250000", kind="invoice")
        page = self.client.get(f"/api/factures/{inv.token}/").json()
        self.assertEqual(page["mobile_number"], "+221 78 309 56 56")
        self.assertEqual([m["value"] for m in page["methods"]], ["wave", "orange_money", "virement"])
        url = f"/api/factures/{inv.token}/declarer/"
        self.assertEqual(self.client.post(url, {"amount_fcfa": 250000, "method": "wave"}, format="json").status_code, 400)  # référence
        self.assertEqual(self.client.post(url, {"amount_fcfa": 300000, "method": "wave", "transaction_ref": "W1"}, format="json").status_code, 400)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            ok = self.client.post(url, {"amount_fcfa": 250000, "method": "wave", "transaction_ref": "WV-555",
                                        "proof": SimpleUploadedFile("capture.png", b"\x89PNG", "image/png")})
        self.assertEqual(ok.status_code, 200, ok.content)
        inv.refresh_from_db()
        self.assertEqual(inv.status, "in_progress")
        self.assertFalse(Receipt.objects.exists())  # aucun reçu avant confirmation
        self.assertIn("Paiement à vérifier", mail.outbox[-1].subject)
        again = self.client.post(url, {"amount_fcfa": 250000, "method": "wave", "transaction_ref": "WV-555"}, format="json")
        self.assertEqual(again.status_code, 400)  # même paiement déclaré deux fois
        p = inv.payments.get()
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(f"{URL}paiements/{p.pk}/confirmer/")
        self.assertEqual(r.status_code, 200, r.content)
        inv.refresh_from_db()
        self.assertEqual((inv.status, Receipt.objects.get().final), ("paid", True))
        self.assertEqual(mail.outbox[-1].subject, "Votre paiement est bien reçu")

    def test_reject_tells_the_payer_and_allows_a_new_try(self):
        c = self.login()
        inv = self.invoice(c, amount_fcfa="250000", kind="invoice")
        self.client.post(f"/api/factures/{inv.token}/declarer/", {"amount_fcfa": 250000, "method": "orange_money", "transaction_ref": "OM-1"}, format="json")
        p = inv.payments.get()
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            c.post(f"{URL}paiements/{p.pk}/rejeter/", {"reason": "Aucun paiement reçu à ce numéro"}, format="json")
        inv.refresh_from_db()
        self.assertEqual(inv.status, "issued")
        self.assertIn("Votre paiement n'a pas pu être confirmé. Aucune somme n'est due", mail.outbox[-1].body)
        retry = self.client.post(f"/api/factures/{inv.token}/declarer/", {"amount_fcfa": 250000, "method": "orange_money", "transaction_ref": "OM-2"}, format="json")
        self.assertEqual(retry.status_code, 200)
