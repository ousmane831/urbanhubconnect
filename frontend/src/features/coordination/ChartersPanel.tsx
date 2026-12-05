import { FileSignature, Printer, QrCode, Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Async } from "../../components/ui/Async";
import { useAsync } from "../../hooks/useAsync";
import { API_BASE } from "../../services/api";
import { coordApi } from "../../services/coordination";
import { apiErrorMessage } from "../../utils/errors";
import { Notice, PageHeader, Panel, Pill } from "./ui";

const FILTERS: [string, string][] = [["", "Toutes"], ["sent", "Envoyées"], ["paper", "Papier à valider"], ["signed", "Signées"], ["refused", "Refusées"], ["expired", "Expirées"]];
const TONE: Record<string, "green" | "gold" | "red" | "grey" | "navy"> = { signed: "green", paper: "gold", sent: "navy", refused: "red", expired: "grey", to_sign: "grey" };
const SOURCE: Record<string, string> = { membership: "Adhésion", partnership: "Partenariat", stand: "Stand", volunteer: "Bénévole", accueil: "Sur place", manuel: "Envoi manuel" };

/** Chartes : signatures en ligne, versions papier, contre-signature du réseau, envoi manuel et QR code de l'accueil. */
export function ChartersPanel() {
  const [filter, setFilter] = useState("");
  const [version, setVersion] = useState(0);
  const state = useAsync(() => coordApi.charters(filter), [filter, version]);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ kind: "network", name: "", email: "", organization: "" });

  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setNotice(null);
    try { setNotice({ ok: true, text: await fn() }); setVersion((v) => v + 1); }
    catch (e) { setNotice({ ok: false, text: apiErrorMessage(e) }); }
    finally { setBusy(false); }
  };
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (!form.email.trim()) return setNotice({ ok: false, text: "Indiquez l'adresse e-mail." });
    run(async () => { const t = await coordApi.charterSend(form); setForm({ ...form, name: "", email: "", organization: "" }); return t; });
  };
  const btn = "inline-flex min-h-[40px] items-center gap-1.5 rounded-lg px-3 text-sm font-semibold disabled:opacity-60";

  return (
    <div>
      <PageHeader title="Chartes" description="Envoi automatique à la validation d'une adhésion, d'un partenariat, d'un stand ou d'un bénévole ; signature en ligne ; PDF signé envoyé au signataire et à la Coordination." />
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <Async state={state}>{(d) => (
        <div className="space-y-6">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filtrer par état">
            {FILTERS.map(([v, l]) => (
              <button key={v} onClick={() => setFilter(v)} aria-pressed={filter === v}
                className={`min-h-[40px] rounded-full px-4 text-sm font-semibold ${filter === v ? "bg-navy text-white" : "bg-white text-navy shadow-soft"}`}>
                {l}{v && d.counts[v] ? ` (${d.counts[v]})` : ""}</button>))}
          </div>

          <Panel title={`Signatures (${d.rows.length})`} icon={FileSignature}>
            {!d.rows.length ? <p className="text-navy/60">Aucune Charte pour ce filtre.</p> : (
              <ul className="divide-y divide-navy/10">{d.rows.map((r) => (
                <li key={r.id} className="flex flex-col gap-2 py-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="min-w-0">
                    <p className="font-semibold">{r.name || r.email} <span className="text-sm font-normal text-navy/60">{r.reference}</span></p>
                    <p className="break-words text-sm text-navy/70">{[r.organization, r.charter, SOURCE[r.source] ?? r.source, r.email].filter(Boolean).join(" · ")}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5"><Pill tone={TONE[r.status] ?? "grey"}>{r.status_label}</Pill>
                      {r.countersigned && <Pill tone="green">Contre-signée</Pill>}{r.reminded && r.status === "sent" && <Pill>Relancée</Pill>}</div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {r.status === "signed" && !r.countersigned && <button disabled={busy} onClick={() => run(() => coordApi.charterAct(r.id, "countersign"))} className={`${btn} bg-green text-white hover:bg-green-2`}>Contre-signer</button>}
                    {r.status === "paper" && <button disabled={busy} onClick={() => run(() => coordApi.charterAct(r.id, "validate_paper"))} className={`${btn} bg-green text-white hover:bg-green-2`}>Valider la version papier</button>}
                    {["sent", "expired", "to_sign"].includes(r.status) && <button disabled={busy} onClick={() => run(() => coordApi.charterAct(r.id, "resend"))} className={`${btn} border border-navy/20 hover:bg-offwhite`}><Send className="h-3.5 w-3.5" aria-hidden />Renvoyer le lien</button>}
                    {r.has_pdf && <a href={`${API_BASE}/coordination/chartes/${r.id}/fichier/pdf/`} className={`${btn} border border-navy/20 hover:bg-offwhite`}>PDF signé</a>}
                    {r.has_paper && <a href={`${API_BASE}/coordination/chartes/${r.id}/fichier/papier/`} className={`${btn} border border-navy/20 hover:bg-offwhite`}>Version papier</a>}
                  </div>
                </li>))}</ul>)}
          </Panel>

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Envoyer une Charte" icon={Send}>
              <form onSubmit={send} className="space-y-3">
                <select aria-label="Charte" className="field" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                  <option value="network">Charte du réseau</option><option value="volunteer">Charte du bénévole</option></select>
                <input aria-label="Nom et prénom" placeholder="Nom et prénom" className="field" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                <input aria-label="Organisation" placeholder="Organisation" className="field" value={form.organization} onChange={(e) => setForm({ ...form, organization: e.target.value })} />
                <input aria-label="E-mail" type="email" placeholder="E-mail" className="field" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
                <button disabled={busy} className="min-h-[44px] rounded-lg bg-green px-5 font-semibold text-white hover:bg-green-2 disabled:opacity-60">Envoyer le lien de signature</button>
                <p className="text-sm text-navy/60">Pour un membre fondateur sans dossier en ligne. Les dossiers validés reçoivent leur Charte automatiquement.</p>
              </form>
            </Panel>
            <Panel title="Signature sur place (11 décembre)" icon={QrCode}>
              <div className="text-center">
                <img src={`${API_BASE}/chartes/sur-place/qr.png`} alt={`QR code vers ${d.sign_url}`} className="mx-auto h-48 w-48" />
                <p className="mt-2 font-heading text-lg font-bold">{d.sign_url.replace(/^https?:\/\//, "")}</p>
                <button onClick={() => window.open(`${API_BASE}/chartes/sur-place/qr.png`, "_blank")} className={`${btn} mt-3 border border-navy/20 hover:bg-offwhite`}><Printer className="h-4 w-4" aria-hidden />Ouvrir le QR code pour l'imprimer</button>
                <p className="mt-3 text-sm text-navy/60">À afficher à l'accueil : chacun signe depuis son téléphone et reçoit le PDF signé par e-mail.</p>
              </div>
            </Panel>
          </div>
        </div>)}
      </Async>
    </div>
  );
}
