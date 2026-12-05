import { Download, FilePlus2, Receipt as ReceiptIcon, ScrollText, Send, Wallet } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Async } from "../../components/ui/Async";
import { useAsync } from "../../hooks/useAsync";
import { billingExportUrl, billingFileUrl, coordApi, type BillingBoard, type BillingInvoice } from "../../services/coordination";
import { apiErrorMessage } from "../../utils/errors";
import { Notice, PageHeader, Panel, Pill } from "./ui";

const fcfa = (n: number) => `${n.toLocaleString("fr-FR").replace(/ /g, " ")} FCFA`;
const TONE: Record<string, "green" | "gold" | "red" | "grey" | "navy"> = {
  paid: "green", partial: "gold", issued: "navy", in_progress: "gold", failed: "red", expired: "grey", refunded: "grey", cancelled: "grey",
};
const today = () => new Date().toISOString().slice(0, 10);
const btn = "inline-flex min-h-[40px] items-center gap-1.5 rounded-lg px-3 text-sm font-semibold disabled:opacity-60";

function NewInvoice({ onDone }: { onDone: (msg: string) => void }) {
  const [f, setF] = useState({ payer_name: "", payer_organization: "", payer_email: "", object: "", amount_fcfa: "", kind: "invoice", dossier_ref: "", due_date: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try { onDone((await coordApi.billingCreate(f)).detail); setF({ ...f, payer_name: "", payer_organization: "", payer_email: "", object: "", amount_fcfa: "", dossier_ref: "", due_date: "" }); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(false); }
  };
  const input = (k: keyof typeof f, label: string, type = "text") => (
    <div><label htmlFor={`inv-${k}`} className="mb-1 block text-sm font-semibold">{label}</label>
      <input id={`inv-${k}`} type={type} className="field" value={f[k]} onChange={set(k)} /></div>);
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      {input("payer_name", "Payeur *")}{input("payer_organization", "Organisation")}
      {input("payer_email", "E-mail du payeur *", "email")}{input("object", "Objet *")}
      {input("amount_fcfa", "Montant (FCFA) *")}
      <div><label htmlFor="inv-kind" className="mb-1 block text-sm font-semibold">Type</label>
        <select id="inv-kind" className="field" value={f.kind} onChange={set("kind")}>
          <option value="invoice">Facture</option><option value="deposit">Facture d'acompte (50 %)</option><option value="balance">Facture de solde</option></select></div>
      {input("dossier_ref", "Dossier lié (UHC-…, PAR-…, STD-…)")}{input("due_date", "Échéance", "date")}
      {error && <p role="alert" className="font-semibold text-red-800 sm:col-span-2">{error}</p>}
      <div className="sm:col-span-2">
        <button disabled={busy} className="min-h-[48px] rounded-lg bg-green px-6 font-semibold text-white hover:bg-green-2 disabled:opacity-60">Émettre et envoyer la facture</button>
        <p className="mt-2 text-sm text-navy/60">Le numéro suit la série en cours, sans trou ni doublon. Émettez une facture seulement après validation du dossier (convention, confirmation du stand…).</p>
      </div>
    </form>
  );
}

function RecordPayment({ inv, methods, onDone }: { inv: BillingInvoice; methods: BillingBoard["methods"]; onDone: (r: { detail: string; invoice: BillingInvoice }) => void }) {
  const [f, setF] = useState({ amount_fcfa: String(inv.due_fcfa), method: "virement", transaction_ref: "", paid_on: today(), note: "" });
  const [proof, setProof] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, v));
    if (proof) form.append("proof", proof);
    setBusy(true); setError("");
    try { onDone(await coordApi.billingPay(inv.id, form)); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(false); }
  };
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <form onSubmit={submit} className="mt-3 grid gap-3 rounded-lg border border-navy/15 bg-offwhite p-4 sm:grid-cols-2" aria-label="Enregistrer un paiement">
      <div><label htmlFor="pay-amount" className="mb-1 block text-sm font-semibold">Montant reçu (FCFA)</label><input id="pay-amount" inputMode="numeric" className="field" value={f.amount_fcfa} onChange={set("amount_fcfa")} /></div>
      <div><label htmlFor="pay-method" className="mb-1 block text-sm font-semibold">Mode</label>
        <select id="pay-method" className="field" value={f.method} onChange={set("method")}>{methods.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}</select></div>
      <div><label htmlFor="pay-ref" className="mb-1 block text-sm font-semibold">Référence de transaction</label><input id="pay-ref" className="field" value={f.transaction_ref} onChange={set("transaction_ref")} /></div>
      <div><label htmlFor="pay-date" className="mb-1 block text-sm font-semibold">Date du paiement</label><input id="pay-date" type="date" max={today()} className="field" value={f.paid_on} onChange={set("paid_on")} /></div>
      <div className="sm:col-span-2"><label htmlFor="pay-proof" className="mb-1 block text-sm font-semibold">Pièce justificative (PDF, JPG, PNG)</label>
        <input id="pay-proof" type="file" accept="application/pdf,image/jpeg,image/png" className="field py-2" onChange={(e) => setProof(e.target.files?.[0] ?? null)} /></div>
      {error && <p role="alert" className="font-semibold text-red-800 sm:col-span-2">{error}</p>}
      <div className="sm:col-span-2"><button disabled={busy} className="min-h-[44px] rounded-lg bg-green px-5 font-semibold text-white hover:bg-green-2 disabled:opacity-60">Enregistrer et envoyer le reçu</button></div>
    </form>
  );
}

function InvoiceDetail({ id, methods, onChanged }: { id: number; methods: BillingBoard["methods"]; onChanged: (msg: string, ok?: boolean) => void }) {
  const [version, setVersion] = useState(0);
  const state = useAsync(() => coordApi.billingInvoice(id), [id, version]);
  const [paying, setPaying] = useState(false);
  const run = async (fn: () => Promise<{ detail: string }>) => {
    try { onChanged((await fn()).detail); setVersion((v) => v + 1); setPaying(false); }
    catch (e) { onChanged(apiErrorMessage(e), false); }
  };
  return (
    <Async state={state}>{(inv) => (
      <div className="mt-3 space-y-3 rounded-xl border border-navy/10 bg-white p-4">
        <div className="flex flex-wrap gap-2">
          <a href={billingFileUrl("facture", inv.id)} className={`${btn} border border-navy/20 hover:bg-offwhite`}><Download className="h-3.5 w-3.5" aria-hidden />PDF de la facture</a>
          <button onClick={() => run(() => coordApi.billingInvoiceAct(inv.id, "renvoyer"))} className={`${btn} border border-navy/20 hover:bg-offwhite`}><Send className="h-3.5 w-3.5" aria-hidden />Renvoyer</button>
          {inv.due_fcfa > 0 && inv.status !== "cancelled" && <button onClick={() => setPaying((p) => !p)} className={`${btn} bg-green text-white hover:bg-green-2`}><Wallet className="h-3.5 w-3.5" aria-hidden />Enregistrer un paiement</button>}
          {!inv.paid_fcfa && inv.status !== "cancelled" && <button onClick={() => { const reason = window.prompt("Motif de l'annulation de la facture ?"); if (reason) run(() => coordApi.billingInvoiceAct(inv.id, "annuler", { reason })); }} className={`${btn} border border-red-300 text-red-800`}>Annuler</button>}
        </div>
        {paying && <RecordPayment inv={inv} methods={methods} onDone={(r) => { onChanged(r.detail); setVersion((v) => v + 1); setPaying(false); }} />}
        {!inv.payments?.length ? <p className="text-sm text-navy/60">Aucun paiement.</p> : (
          <ul className="divide-y divide-navy/10">{inv.payments.map((p) => (
            <li key={p.id} className="py-2 text-sm">
              <p className="font-semibold">{fcfa(p.amount_fcfa)} · {p.method} · {new Date(`${p.paid_on}T12:00:00Z`).toLocaleDateString("fr-FR")} <Pill tone={p.status === "confirmed" ? "green" : p.status === "to_check" ? "gold" : "grey"}>{p.status_label}</Pill></p>
              {p.transaction_ref && <p className="text-navy/65">Réf. {p.transaction_ref}</p>}
              <div className="mt-1 flex flex-wrap gap-2">
                {p.has_proof && <a href={billingFileUrl("justificatif", p.id)} className="font-semibold text-green underline">Justificatif</a>}
                {p.receipts.map((r) => (
                  <span key={r.id} className="inline-flex flex-wrap items-center gap-2">
                    <a href={billingFileUrl("recu", r.id)} className="font-semibold text-green underline">{r.number}</a>
                    <span className="text-navy/60">{r.kind}{r.final ? " · soldée" : ""}{r.replaces ? ` (remplace ${r.replaces})` : ""}</span>
                    <button onClick={() => run(() => coordApi.billingReceiptAct(r.id, "renvoyer"))} className="text-navy/60 underline">renvoyer</button>
                    {r.kind === "Reçu de paiement" && <button onClick={() => { const reason = window.prompt("Erreur corrigée (ex. mauvais mode de paiement) ?"); if (!reason) return; const method = window.prompt("Mode correct (orange_money, wave, virement, cheque, especes) ? Laissez vide pour ne pas changer.") ?? ""; const transaction_ref = window.prompt("Référence de transaction correcte ? Laissez vide pour ne pas changer.") ?? ""; run(() => coordApi.billingReceiptAct(r.id, "rectifier", { reason, ...(method ? { method } : {}), ...(transaction_ref ? { transaction_ref } : {}) })); }} className="text-navy/60 underline">rectifier</button>}
                  </span>))}
                {p.status === "confirmed" && <button onClick={() => { const reason = window.prompt("Décision écrite de remboursement (référence ou motif) ?"); if (reason) run(() => coordApi.billingRefund(p.id, reason)); }} className="text-red-800 underline">rembourser</button>}
                {p.status === "to_check" && (
                  <>
                    <button onClick={() => run(() => coordApi.billingCheck(p.id, "confirmer"))} className={`${btn} bg-green text-white hover:bg-green-2`}>Confirmer la réception</button>
                    <button onClick={() => { const reason = window.prompt("Motif du rejet (ex. aucun paiement reçu à ce numéro) ?"); if (reason !== null) run(() => coordApi.billingCheck(p.id, "rejeter", reason)); }} className={`${btn} border border-red-300 text-red-800`}>Rejeter</button>
                  </>)}
              </div>
            </li>))}</ul>)}
      </div>)}
    </Async>
  );
}

/** Facturation : factures numérotées sans trou, paiements manuels avec justificatif, reçus automatiques, export comptable. */
export function BillingPanel() {
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [version, setVersion] = useState(0);
  const state = useAsync(() => coordApi.billing(status, query), [status, query, version]);
  const [open, setOpen] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [showLog, setShowLog] = useState(false);
  const journal = useAsync(() => (showLog ? coordApi.billingJournal() : Promise.resolve([])), [showLog, version]);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const note = (text: string, ok = true) => { setNotice({ ok, text }); if (ok) setVersion((v) => v + 1); };

  return (
    <div>
      <PageHeader title="Facturation" description="Factures, paiements et reçus. Un paiement n'est jamais demandé au dépôt d'un formulaire : il suit la validation du dossier et l'émission d'une facture."
        actions={<a href={billingExportUrl()} className={`${btn} border border-navy/20 bg-white hover:bg-offwhite`}><Download className="h-4 w-4" aria-hidden />Export comptable (CSV)</a>} />
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <Async state={state}>{(d) => (
        <div className="space-y-6">
          {d.overview.to_check > 0 && (
            <button onClick={() => setStatus("in_progress")} className="w-full rounded-xl border border-gold/50 bg-gold/10 p-4 text-left font-semibold">
              {d.overview.to_check} paiement{d.overview.to_check > 1 ? "s" : ""} déclaré{d.overview.to_check > 1 ? "s" : ""} à vérifier : ouvrez la facture, vérifiez la réception (Wave, Orange Money ou banque), puis confirmez ou rejetez.</button>)}
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
            {[[fcfa(d.overview.paid_today), "payés aujourd'hui"], [`${d.overview.unpaid_count}`, `factures impayées · ${fcfa(d.overview.unpaid_fcfa)}`],
              [`${d.overview.due_soon}`, "échéances sous 7 jours"], [String(d.overview.last_invoice).padStart(4, "0"), "dernière facture émise"]].map(([v, l]) => (
              <div key={l} className="rounded-xl bg-white p-3 text-center shadow-soft"><dd className="font-heading text-xl font-extrabold sm:text-2xl">{v}</dd><dt className="text-xs text-navy/70 sm:text-sm">{l}</dt></div>))}
          </dl>

          <Panel title="Nouvelle facture" icon={FilePlus2} actions={<button onClick={() => setCreating((c) => !c)} className={`${btn} border border-navy/20 hover:bg-offwhite`}>{creating ? "Fermer" : "Émettre une facture"}</button>}>
            {creating ? <NewInvoice onDone={(m) => { note(m); setCreating(false); }} /> : <p className="text-sm text-navy/60">Adhésion, formule de partenariat, stand, acompte ou solde.</p>}
          </Panel>

          <Panel title={`Factures (${d.invoices.length})`} icon={ReceiptIcon}>
            <div className="mb-4 flex flex-col gap-2 sm:flex-row">
              <select aria-label="État" className="field sm:max-w-[14rem]" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">Tous les états</option>{d.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select>
              <input aria-label="Rechercher" placeholder="Payeur, e-mail, dossier ou n° de facture" className="field" value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            {!d.invoices.length ? <p className="text-navy/60">Aucune facture.</p> : (
              <ul className="divide-y divide-navy/10">{d.invoices.map((i) => (
                <li key={i.id} className="py-3">
                  <button onClick={() => setOpen(open === i.id ? null : i.id)} aria-expanded={open === i.id} className="flex w-full flex-col gap-1 text-left sm:flex-row sm:items-center sm:justify-between">
                    <span className="min-w-0"><span className="font-semibold">N° {i.number} · {i.payer_name}</span>
                      <span className="block text-sm text-navy/65">{[i.kind, i.object, i.dossier_ref].filter(Boolean).join(" · ")}</span></span>
                    <span className="flex shrink-0 items-center gap-2"><span className="text-sm font-semibold">{fcfa(i.amount_fcfa)}{i.due_fcfa && i.due_fcfa !== i.amount_fcfa ? ` · reste ${fcfa(i.due_fcfa)}` : ""}</span>
                      <Pill tone={TONE[i.status] ?? "grey"}>{i.status_label}</Pill></span>
                  </button>
                  {open === i.id && <InvoiceDetail id={i.id} methods={d.methods} onChanged={note} />}
                </li>))}</ul>)}
          </Panel>

          {d.can_read_log && (
            <Panel title="Journal des opérations sensibles" icon={ScrollText} actions={<button onClick={() => setShowLog((s) => !s)} className={`${btn} border border-navy/20 hover:bg-offwhite`}>{showLog ? "Masquer" : "Afficher"}</button>}>
              {showLog && (journal.data?.length ? (
                <ul className="divide-y divide-navy/10 text-sm">{journal.data.map((l) => (
                  <li key={l.at + l.action} className="py-2"><span className="font-semibold">{new Date(l.at).toLocaleString("fr-FR")}</span> · {l.user} · {l.action}{l.detail ? ` · ${l.detail}` : ""}</li>))}</ul>
              ) : <p className="text-sm text-navy/60">Aucune opération.</p>)}
            </Panel>)}
        </div>)}
      </Async>
    </div>
  );
}
