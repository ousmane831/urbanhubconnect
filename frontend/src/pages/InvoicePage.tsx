import { Download, FileText, Landmark, Smartphone } from "lucide-react";
import { useParams } from "react-router-dom";
import { Container } from "../components/ui/Container";
import { ErrorState, Loading } from "../components/ui/States";
import { useAsync } from "../hooks/useAsync";
import { useSeo } from "../hooks/useSeo";
import { API_BASE, getInvoice } from "../services/api";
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
            {d.online_payment
              ? <p className="flex items-center gap-2 font-semibold"><Smartphone className="h-5 w-5 text-green" aria-hidden />Paiement par Orange Money ou Wave : bientôt disponible sur cette page.</p>
              : null}
            {d.bank_details && (
              <div className="rounded-lg bg-offwhite p-4">
                <p className="flex items-center gap-2 font-semibold"><Landmark className="h-5 w-5 text-green" aria-hidden />Par virement</p>
                <p className="mt-2 whitespace-pre-line text-sm">{d.bank_details}</p>
                <p className="mt-2 text-sm font-semibold">Référence à indiquer : facture n° {d.number}</p>
              </div>)}
            <p className="text-sm text-navy/70">Vous pouvez aussi régler auprès de la Coordination (chèque ou espèces). Un reçu vous est envoyé à chaque paiement confirmé.</p>
            {d.beneficiary && <p className="whitespace-pre-line text-xs text-navy/60">Bénéficiaire : {d.beneficiary}</p>}
          </section>)}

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
