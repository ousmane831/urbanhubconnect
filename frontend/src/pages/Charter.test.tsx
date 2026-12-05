import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

const charter = {
  title: "Charte d'Urban Hub Connect", subtitle: "Le réseau", version: "1.0", published_on: "2026-12-05", kind: "network",
  body: "## Article 1 · Raison d'être\nFaire naître de la proximité.", formula: "Je souscris aux principes et aux engagements de la présente Charte.",
  mention: "La signature de la Charte ne remplace pas le bulletin d'adhésion et ne vaut ni admission, ni attribution du statut de membre fondateur.",
  status: "sent", status_label: "Envoyée", reference: "CH-00001", name: "Awa Ndiaye", organization: "Sen Agro", signed_at: null, countersigned: false,
};
const { api } = vi.hoisted(() => ({
  api: {
    getCharter: vi.fn(), signCharter: vi.fn(), refuseCharter: vi.fn(), sendCharterPaper: vi.fn(), renewCharter: vi.fn(), startCharterOnSite: vi.fn(),
    charterReadingUrl: () => "/api/chartes/t/lecture.pdf", charterSignedUrl: () => "/api/chartes/t/signee.pdf",
  },
}));
vi.mock("../services/api", () => api);
import Charter from "./Charter";

HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as unknown as HTMLCanvasElement["getContext"];
const page = () => render(<MemoryRouter initialEntries={["/charte/t"]}><Routes><Route path="/charte/:token" element={<Charter />} /></Routes></MemoryRouter>);

describe("Signature en ligne de la Charte", () => {
  it("affiche le texte intégral et signe avec le nom saisi", async () => {
    api.getCharter.mockResolvedValue(charter);
    api.signCharter.mockResolvedValue({ ...charter, status: "signed", signed_at: "2026-12-11T10:00:00Z", detail: "Merci : votre Charte est signée." });
    page();
    expect(await screen.findByRole("heading", { name: "Charte d'Urban Hub Connect" })).toBeInTheDocument();
    expect(screen.getByText(/ne remplace pas le bulletin d'adhésion/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Nom et prénom du signataire/)).toHaveValue("Awa Ndiaye");
    const box = screen.getByRole("checkbox", { name: /J'ai lu la Charte/ });
    expect(box).not.toBeChecked();  // jamais précochée
    await userEvent.click(screen.getByText("Saisir mon nom"));
    await userEvent.type(screen.getByLabelText("Nom saisi comme signature"), "Awa Ndiaye");
    await userEvent.click(box);
    await userEvent.click(screen.getByRole("button", { name: "Signer la Charte" }));
    expect(api.signCharter).toHaveBeenCalledWith("t", expect.objectContaining({ accepted: true, signature_typed: "Awa Ndiaye", signature_image: "" }));
    expect(await screen.findByText("Merci : votre Charte est signée.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Télécharger le PDF signé/ })).toBeInTheDocument();
  });

  it("propose un nouveau lien quand le lien a expiré", async () => {
    api.getCharter.mockResolvedValue({ ...charter, status: "expired" });
    page();
    expect(await screen.findByText("Ce lien a expiré.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Signer la Charte" })).not.toBeInTheDocument();
  });
});
