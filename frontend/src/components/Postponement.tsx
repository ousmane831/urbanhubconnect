import { ArrowRight, Download, Info, X } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import poster from "../assets/affiche-report-grand-week-end.jpg";
import { useSiteSettings } from "../hooks/useSiteSettings";
import { Container } from "./ui/Container";

export const GWE_PATH = "/evenements/grand-week-end-du-pole-2026";
export const POSTER_ALT =
  "Affiche : Information importante. Le Grand Week-End du Pôle est reporté au mois de mars 2027. La nouvelle date vous sera " +
  "communiquée prochainement. Votre inscription est conservée.";

/** Report du Grand Week-End (réglé dans l'administration : paramètres du site). `null` si l'événement n'est pas reporté. */
export function usePostponement() {
  const s = useSiteSettings();
  return s.gwe_postponed ? { label: s.gwe_postponed_label || "Date reportée", text: s.gwe_postponed_text ?? "" } : null;
}

const DISMISS_KEY = "report-gwe-ferme";

/** Bandeau fin en haut de toutes les pages ; il peut être fermé (le temps de la visite). Absent de la page de l'événement,
 *  qui affiche déjà l'annonce complète. */
export function PostponementBanner() {
  const p = usePostponement();
  const { pathname } = useLocation();
  const [closed, setClosed] = useState(() => sessionStorage.getItem(DISMISS_KEY) === "1");
  if (!p || closed || pathname.startsWith(GWE_PATH)) return null;
  return (
    <div role="region" aria-label="Information importante" className="bg-gold text-navy">
      <Container className="flex items-center gap-3 py-2.5 text-sm sm:text-base">
        <Info className="h-5 w-5 shrink-0" aria-hidden />
        <p className="flex-1">
          <strong>Le Grand Week-End du Pôle est {lowerFirst(p.label)}.</strong>{" "}
          <span className="hidden sm:inline">Votre inscription est conservée.</span>{" "}
          <Link to={`${GWE_PATH}#report`} className="whitespace-nowrap font-semibold underline underline-offset-4">En savoir plus</Link>
        </p>
        <button onClick={() => { sessionStorage.setItem(DISMISS_KEY, "1"); setClosed(true); }}
          className="grid h-9 w-9 shrink-0 place-items-center rounded-md hover:bg-navy/10" aria-label="Fermer l'information">
          <X className="h-5 w-5" aria-hidden />
        </button>
      </Container>
    </div>
  );
}

/** Annonce complète sur la page de l'événement : message en texte (lisible, accessible, référencé) et affiche officielle. */
export function PostponementNotice({ label, text }: { label: string; text: string }) {
  const { phone, email } = useSiteSettings();
  return (
    <section id="report" aria-labelledby="report-title" className="scroll-mt-28 bg-offwhite py-12 sm:py-16">
      <Container>
        <div className="grid items-center gap-8 overflow-hidden rounded-3xl bg-white p-6 shadow-lift ring-1 ring-navy/5 sm:p-10 lg:grid-cols-[1.2fr_1fr] lg:gap-12">
          <div>
            <p className="text-sm font-bold uppercase tracking-[0.16em] text-gold">Information importante</p>
            <h2 id="report-title" className="mt-3 text-3xl leading-tight sm:text-4xl">Le Grand Week-End du Pôle est {lowerFirst(label)}</h2>
            {text.split(/\n+/).filter(Boolean).map((t) => <p key={t} className="mt-4 text-lg text-navy/80">{t}</p>)}
            <p className="mt-6 text-navy/70">
              Une question ? <a href={`tel:${phone.replace(/\s/g, "")}`} className="font-semibold text-green hover:underline">{phone}</a>
              {" · "}<a href={`mailto:${email}`} className="font-semibold text-green hover:underline">{email}</a>
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/suivi" className="inline-flex min-h-[48px] items-center gap-2 rounded-lg bg-green px-5 font-semibold text-white hover:bg-green-2">
                Retrouver mon inscription<ArrowRight className="h-4 w-4" aria-hidden /></Link>
              <a href={poster} download="affiche-report-grand-week-end-du-pole.jpg"
                className="inline-flex min-h-[48px] items-center gap-2 rounded-lg border border-navy/20 px-5 font-semibold hover:bg-offwhite">
                <Download className="h-4 w-4" aria-hidden />Télécharger l'affiche</a>
            </div>
          </div>
          <a href={poster} target="_blank" rel="noopener noreferrer" className="mx-auto block w-full max-w-sm" title="Afficher l'affiche en grand">
            <img src={poster} alt={POSTER_ALT} width={1024} height={1280} loading="lazy" className="h-auto w-full rounded-2xl shadow-lg ring-1 ring-navy/10" />
          </a>
        </div>
      </Container>
    </section>
  );
}

/** Encadré qui remplace le compte à rebours (fond sombre). Reprend la première phrase du message du report. */
export function PostponedBox({ label, text }: { label: string; text: string }) {
  const first = (text.match(/^[^.!?]*[.!?]/) ?? [text])[0].trim();
  return (
    <div>
      <p className="text-sm font-semibold uppercase tracking-wider text-white/70">Information importante</p>
      <p className="mt-2 font-heading text-4xl font-extrabold uppercase leading-none text-gold-light sm:text-5xl">Reporté</p>
      <p className="mt-3 font-heading text-lg font-bold text-white">{label.replace(/^Reporté\s*/i, "").replace(/^./, (c) => c.toUpperCase())}</p>
      {first && <p className="mt-2 text-white/80">{first}</p>}
    </div>
  );
}

export const lowerFirst = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
