import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

const invoice = {
  id: 1, number: "0114", kind: "Facture d'acompte", status: "issued", status_label: "Facture émise", payer_name: "Banque X",
  payer_organization: "", payer_email: "p@x.org", object: "Partenariat Officiel", amount_fcfa: 1250000, paid_fcfa: 0, due_fcfa: 1250000,
  dossier_ref: "PAR-00012", due_date: null, issued_at: "2026-12-05T10:00:00Z", sent: true, payments: [],
};
const { api } = vi.hoisted(() => ({
  api: {
    billing: vi.fn(), billingInvoice: vi.fn(), billingPay: vi.fn(), billingCreate: vi.fn(), billingInvoiceAct: vi.fn(),
    billingRefund: vi.fn(), billingReceiptAct: vi.fn(), billingJournal: vi.fn().mockResolvedValue([]),
  },
}));
vi.mock("../../services/coordination", () => ({
  coordApi: api, billingFileUrl: () => "/f", billingExportUrl: () => "/api/coordination/facturation/export.csv",
}));
import { BillingPanel } from "./BillingPanel";

describe("Facturation", () => {
  it("affiche les factures et enregistre un paiement avec justificatif", async () => {
    api.billing.mockResolvedValue({
      overview: { paid_today: 0, unpaid_count: 1, unpaid_fcfa: 1250000, due_soon: 0, to_check: 0, last_invoice: 114 },
      invoices: [invoice], statuses: [{ value: "issued", label: "Facture émise" }],
      methods: [{ value: "virement", label: "Virement" }, { value: "wave", label: "Wave" }], can_read_log: false,
    });
    api.billingInvoice.mockResolvedValue(invoice);
    api.billingPay.mockResolvedValue({ detail: "Paiement enregistré : reçu REC-2026-0001 envoyé à p@x.org.", invoice });
    render(<BillingPanel />);
    expect(await screen.findByText("0114")).toBeInTheDocument();  // dernière facture émise
    expect(screen.getByRole("link", { name: /Export comptable/ })).toHaveAttribute("href", "/api/coordination/facturation/export.csv");
    expect(screen.queryByText("Journal des opérations sensibles")).not.toBeInTheDocument();  // réservé au rôle Finance
    await userEvent.click(screen.getByRole("button", { name: /N° 0114 · Banque X/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Enregistrer un paiement/ }));
    expect(screen.getByLabelText("Montant reçu (FCFA)")).toHaveValue("1250000");
    await userEvent.type(screen.getByLabelText("Référence de transaction"), "VIR-77");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer et envoyer le reçu" }));
    const form = api.billingPay.mock.calls[0][1] as FormData;
    expect(api.billingPay.mock.calls[0][0]).toBe(1);
    expect(form.get("method")).toBe("virement");
    expect(form.get("transaction_ref")).toBe("VIR-77");
    expect(await screen.findByText(/reçu REC-2026-0001 envoyé/)).toBeInTheDocument();
  });
});
