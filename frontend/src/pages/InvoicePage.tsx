import { CheckCircle2, Download, FileText, Landmark, Smartphone } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { ErrorMessage, SuccessMessage } from "../components/forms/FormMessage";
import { Container } from "../components/ui/Container";
import { ErrorState, Loading } from "../components/ui/States";
import { useAsync } from "../hooks/useAsync";
import { useSeo } from "../hooks/useSeo";
import { API_BASE, declarePayment, getInvoice, type PublicInvoice } from "../services/api";
import { apiErrorMessage } from "../utils/errors";
import { NotFound } from "./ErrorPage";

/** Page personnelle d'une facture (lien reçu par e-mail) : montant, référence, bénéficiaire, moyens de paiement et reçus.
 *  Le bouton Orange Money / Wave n'apparaît que lorsque le paiement en ligne est activé. Page non référencée. */
export default function InvoicePage() {
  const { token = "" } = useParams();
  useSeo("Ma facture – Urban Hub Connect", "Facture et reçus.", undefined, true);
  const q = useAsync(() => getInvoice(token), [token]);
  if (q.notFound) return <NotFound />;
  if (q.loading) return <Loading />;
  if (!q.data) return <Container className="py-16"><ErrorState message={q.error ?? "Facture indisponible."} onRetry={q.retry} /></Container>;
  const d = q.data;
  const base = `${API_BASE}/factures/${encodeURIComponent(token)}`;
  return (
    <div className="bg-offwhite py-10 sm:py-14">
      <Container className="max-w-2xl space-y-5">
        <section className="card p-5 sm:p-7">
          <p className="text-sm font-bold uppercase tracking-[0.16em] text-green">{d.kind} n° {d.number}</p>
          <h1 className="mt-1 text-2xl sm:text-3xl">{d.object}</h1>
          <p className="mt-1 text-navy/70">{d.payer_name}</p>
          <dl className="mt-5 grid grid-cols-3 gap-2 text-center">
            {[["Montant", d.amount], ["Payé", d.paid], ["Reste à payer", d.due]].map(([k, v]) => (
              <div key={k} className="rounded-xl bg-offwhite p-3"><dt className="text-xs text-navy/60">{k}</dt><dd className="font-heading font-bold">{v}</dd></div>))}
          </dl>
          <p className="mt-4 font-semibold">État : {d.status_label}</p>
          <a href={`${base}/facture.pdf`} className="mt-4 inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-navy/20 px-4 font-semibold hover:bg-offwhite">
            <Download className="h-4 w-4" aria-hidden />Télécharger la facture (PDF)</a>
        </section>

        {d.due_fcfa > 0 && (
          <section className="card space-y-4 p-5 sm:p-7">
            <h2 className="text-xl">Régler cette facture</h2>
            <div className="rounded-lg bg-offwhite p-4">
              <p className="flex items-center gap-2 font-semibold"><Smartphone className="h-5 w-5 text-green" aria-hidden />Par Wave ou Orange Money</p>
              <p className="mt-1 font-heading text-2xl font-bold">{d.mobile_number}</p>
              <p className="mt-1 text-sm">Montant : <strong>{d.due}</strong> · référence à indiquer : <strong>facture n° {d.number}</strong></p>
            </div>
            {d.bank_details && (
              <div className="rounded-lg bg-offwhite p-4">
                <p className="flex items-center gap-2 font-semibold"><Landmark className="h-5 w-5 text-green" aria-hidden />Par virement</p>
                <p className="mt-2 whitespace-pre-line text-sm">{d.bank_details}</p>
                <p className="mt-2 text-sm font-semibold">Référence à indiquer : facture n° {d.number}</p>
              </div>)}
            {d.beneficiary && <p className="whitespace-pre-line text-xs text-navy/60">Bénéficiaire : {d.beneficiary}</p>}
          </section>)}

        {!!d.to_check.length && (
          <section className="card p-5 sm:p-7">
            <h2 className="text-xl">Paiement en cours de vérification</h2>
            <ul className="mt-2 space-y-1 text-sm">{d.to_check.map((p) => <li key={p.transaction_ref}>{p.amount} · {p.method} · réf. {p.transaction_ref}</li>)}</ul>
            <p className="mt-2 text-sm text-navy/70">Votre reçu vous est envoyé par e-mail dès que la Coordination a confirmé la réception.</p>
          </section>)}

        {d.due_fcfa > 0 && <DeclareForm token={token} d={d} onDone={q.retry} />}

        {!!d.receipts.length && (
          <section className="card p-5 sm:p-7">
            <h2 className="text-xl">Mes reçus</h2>
            <ul className="mt-3 divide-y divide-navy/10">{d.receipts.map((r) => (
              <li key={r.number} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span><span className="font-semibold">{r.number}</span> · {r.kind} · {r.amount} · {new Date(r.issued_at).toLocaleDateString("fr-FR")}</span>
                <a href={`${base}/recus/${encodeURIComponent(r.number)}.pdf`} className="inline-flex items-center gap-1 font-semibold text-green hover:underline"><FileText className="h-4 w-4" aria-hidden />PDF</a>
              </li>))}</ul>
          </section>)}
      </Container>
    </div>
  );
}

/** « J'ai payé » : déclaration du paiement (aucun reçu tant que la Coordination ne l'a pas confirmé). */
function DeclareForm({ token, d, onDone }: { token: string; d: PublicInvoice; onDone: () => void }) {
  const [f, setF] = useState({ method: d.methods[0]?.value ?? "wave", amount_fcfa: String(d.due_fcfa), transaction_ref: "" });
  const [proof, setProof] = useState<File | null>(null);
  const [state, setState] = useState<{ busy: boolean; ok?: string; error?: string }>({ busy: false });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, v));
    if (proof) form.append("proof", proof);
    setState({ busy: true });
    try { setState({ busy: false, ok: await declarePayment(token, form) }); onDone(); }
    catch (err) { setState({ busy: false, error: apiErrorMessage(err) }); }
  };
  if (state.ok) return <SuccessMessage>{state.ok}</SuccessMessage>;
  return (
    <form onSubmit={submit} noValidate className="card grid gap-4 p-5 sm:grid-cols-2 sm:p-7">
      <h2 className="flex items-center gap-2 text-xl sm:col-span-2"><CheckCircle2 className="h-5 w-5 text-green" aria-hidden />J'ai payé</h2>
      <p className="text-sm text-navy/70 sm:col-span-2">Déclarez votre paiement : la Coordination vérifie sa réception, puis vous envoie votre reçu.</p>
      <div><label htmlFor="dp-method" className="mb-1.5 block font-semibold">Moyen de paiement</label>
        <select id="dp-method" className="field" value={f.method} onChange={set("method")}>{d.methods.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}</select></div>
      <div><label htmlFor="dp-amount" className="mb-1.5 block font-semibold">Montant payé (FCFA)</label>
        <input id="dp-amount" inputMode="numeric" className="field" value={f.amount_fcfa} onChange={set("amount_fcfa")} /></div>
      <div className="sm:col-span-2"><label htmlFor="dp-ref" className="mb-1.5 block font-semibold">Référence de la transaction *</label>
        <input id="dp-ref" className="field" value={f.transaction_ref} onChange={set("transaction_ref")} placeholder="Reçue par SMS ou dans l'application" /></div>
      <div className="sm:col-span-2"><label htmlFor="dp-proof" className="mb-1.5 block font-semibold">Capture ou justificatif (facultatif)</label>
        <input id="dp-proof" type="file" accept="image/jpeg,image/png,application/pdf" className="field py-2" onChange={(e) => setProof(e.target.files?.[0] ?? null)} /></div>
      {state.error && <ErrorMessage className="sm:col-span-2">{state.error}</ErrorMessage>}
      <div className="sm:col-span-2"><button disabled={state.busy} className="min-h-[48px] rounded-lg bg-green px-6 font-semibold text-white hover:bg-green-2 disabled:opacity-60">Déclarer mon paiement</button></div>
    </form>
  );
}
