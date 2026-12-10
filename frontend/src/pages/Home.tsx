import {
  ArrowRight, Briefcase, Building2, CalendarDays, GraduationCap, HandHeart, Landmark, Map, MapPin, Network, Store, Users, UsersRound,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import heroImage from "../assets/banner.png";
import diamniadioImage from "../assets/diamniadio.png";
import lacRoseImage from "../assets/lac_rose.jpg";
import agirImage from "../assets/agir.jpeg";
import connecterImage from "../assets/connecter.jpeg";
import cooperImage from "../assets/cooperer.jpeg";
import { Countdown } from "../components/Countdown";
import { GWE_PATH, PostponedBox, usePostponement } from "../components/Postponement";
import { Button } from "../components/ui/Button";
import { CtaBand, FeatureCard } from "../components/ui/Card";
import { Container, Section, SectionHeading } from "../components/ui/Container";
import { HexPattern } from "../components/ui/HexPattern";
import { EmptyState, ErrorState, Loading } from "../components/ui/States";
import { useAsync } from "../hooks/useAsync";
import { useSeo } from "../hooks/useSeo";
import { getEvent, getFeaturedEvents, getOrganizationFilters } from "../services/api";
import { fmtDays } from "../utils/format";

const PROFILES = [
  { name: "Entreprises", icon: Building2 },
  { name: "Institutions et collectivités", icon: Landmark },
  { name: "Investisseurs et promoteurs", icon: Briefcase },
  { name: "PME, TPE et entrepreneurs", icon: Store },
  { name: "Universités et formation", icon: GraduationCap },
  { name: "Jeunes et communautés", icon: Users },
];
const PILLARS = [
  { verb: "Connecter", text: "Trouver les acteurs du territoire, leurs activités, leurs offres et leurs besoins.", to: "/annuaire", icon: Network, cta: "Explorer l'Annuaire",
    image: connecterImage, alt: "Rencontre entre professionnels dans un hall", accent: "bg-green" },
  { verb: "Coopérer", text: "Rejoindre une commission thématique et construire des projets avec les autres membres.", to: "/nos-actions", icon: HandHeart, cta: "Découvrir nos actions",
    image: cooperImage, alt: "Groupe de travail autour de plans posés sur une table", accent: "bg-gold" },
  { verb: "Agir", text: "Devenir membre du réseau et prendre part à la vie des deux pôles.", to: "/adherer", icon: UsersRound, cta: "Adhérer au réseau",
    image: agirImage, alt: "Plantation d'arbres au bord du Lac Rose", accent: "bg-green" },
];

/** Carte photo cliquable : la photo en haut, entièrement visible ; le texte en dessous, sur fond blanc, parfaitement lisible. */
function PhotoCard({ to, image, alt, accent, icon: Icon, title, cta, compact = false, children }: {
  to: string; image: string; alt: string; accent: string; icon: LucideIcon; title: string; cta: string; compact?: boolean; children: React.ReactNode;
}) {
  return (
    <Link to={to} className="group card card-hover flex h-full flex-col overflow-hidden focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-green/40">
      <div className={`relative overflow-hidden bg-navy ${compact ? "aspect-[16/9]" : "aspect-[16/9] sm:aspect-[2/1]"}`}>
        <img src={image} alt={alt} loading="lazy" decoding="async"
          className="h-full w-full object-cover transition-transform duration-700 ease-out group-hover:scale-105 motion-reduce:transition-none motion-reduce:group-hover:scale-100" />
        <span aria-hidden className={`absolute bottom-0 left-0 h-1.5 w-full ${accent}`} />
      </div>
      <div className={`flex flex-1 flex-col ${compact ? "p-6 sm:p-7" : "p-6 sm:p-8"}`}>
        <h3 className={`flex items-center gap-2.5 text-navy ${compact ? "text-lg leading-snug sm:text-xl" : "text-2xl sm:text-3xl"}`}>
          <Icon className={`shrink-0 text-green ${compact ? "h-5 w-5" : "h-6 w-6"}`} aria-hidden />{title}
        </h3>
        <p className={`mt-2 flex-1 leading-relaxed text-navy/75 ${compact ? "" : "text-base sm:text-lg"}`}>{children}</p>
        <span className={`mt-5 inline-flex items-center gap-1.5 font-semibold text-green ${compact ? "text-sm" : ""}`}>{cta}<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" aria-hidden /></span>
      </div>
    </Link>
  );
}

/** Bandeau événement : reste affiché jusqu'à la fin de l'événement (filtre « à venir » côté API) ;
 *  le compte à rebours vise le début (vendredi 11 décembre 2026, 9 h 30 à Dakar). Texte fixé par la note du 5 novembre 2026. */
function EventBand() {
  const postponed = usePostponement();
  const { data } = useAsync(getFeaturedEvents);
  // Événement reporté : le bandeau reste affiché même après les dates d'origine (le filtre « à venir » l'exclurait)
  const gwe = useAsync(() => (postponed ? getEvent(GWE_PATH.split("/").pop()!).catch(() => null) : Promise.resolve(null)), [!!postponed]);
  const event = postponed ? gwe.data ?? data?.[0] : data?.[0];
  if (!event) return null;
  const name = event.title.replace(/\s+\d{4}$/, "");
  const line = [name, postponed ? postponed.label : fmtDays(event.start_date, event.end_date), event.location].filter(Boolean).join(" · ");
  return (
    <section aria-label="Prochain événement" className="relative z-10 -mt-10 sm:-mt-14">
      <Container>
        <div className="overflow-hidden rounded-3xl bg-green text-white shadow-lift">
          <div className="grid gap-8 p-6 sm:p-10 lg:grid-cols-[1.4fr_auto] lg:items-center">
            <div>
              <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-mint"><CalendarDays className="h-4 w-4" aria-hidden />Prochain grand rendez-vous</p>
              <h2 className="mt-3 text-2xl leading-tight sm:text-3xl">{line}.</h2>
              {event.description && <p className="mt-2 text-lg text-white/90">{event.description}</p>}
              <div className="mt-6 flex flex-col gap-3 sm:flex-row">
                <Button to={`/evenements/${event.slug}#${postponed ? "report" : "programme"}`} variant="light">{postponed ? "En savoir plus" : "Découvrir le programme"}<ArrowRight className="h-4 w-4" aria-hidden /></Button>
                <Button to="/partenaires" variant="ghost">Devenir partenaire</Button>
              </div>
            </div>
            <div className="rounded-2xl bg-white/10 p-5 ring-1 ring-white/15">
              {postponed ? <PostponedBox label={postponed.label} text={postponed.text} /> : <>
                <p className="mb-3 text-sm font-semibold text-white/75">Ouverture dans</p>
                <Countdown target={event.start_date} /></>}
              <p className="mt-4 border-t border-white/15 pt-3 font-heading text-sm font-bold text-gold-light">Deux pôles, un seul élan.</p>
            </div>
          </div>
        </div>
      </Container>
    </section>
  );
}

function Commissions() {
  const { data, error, loading } = useAsync(getOrganizationFilters);
  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} />;
  if (!data?.commissions.length) return <EmptyState message="Les commissions seront présentées prochainement." />;
  return (
    <ol className="grid gap-px overflow-hidden rounded-2xl border border-navy/10 bg-navy/10 sm:grid-cols-2 lg:grid-cols-4">
      {data.commissions.map((c, i) => (
        <li key={c.slug} className="flex gap-4 bg-white p-5 sm:p-6">
          <span className="font-heading text-2xl font-extrabold text-gold tabular-nums">{String(i + 1).padStart(2, "0")}</span>
          <span className="font-semibold leading-snug text-navy">{c.name}</span>
        </li>))}
    </ol>
  );
}

export default function Home() {
  useSeo("Urban Hub Connect", "Urban Hub Connect, le réseau des acteurs des pôles urbains de Diamniadio et du Lac Rose : annuaire, cartographie, événements et adhésion.", "/");
  return (
    <>
      {/* En-tête */}
      <section className="relative overflow-hidden bg-navy pb-20 text-white sm:pb-28">
        <div aria-hidden className="pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_left,black,transparent_70%)]"><HexPattern className="text-white/[0.07]" /></div>
        <Container className="relative grid gap-12 pt-12 sm:pt-20 lg:grid-cols-[1.1fr_1fr] lg:items-center lg:gap-16">
          <div>
            <p className="eyebrow !text-gold-light">Diamniadio · Lac Rose</p>
            <h1 className="mt-5 text-4xl leading-[1.04] sm:text-6xl lg:text-[4.25rem]">Deux pôles, <span className="text-mint">un seul élan.</span></h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-white/80 sm:text-xl">Institutions, entreprises, écoles, associations et talents des pôles urbains de Diamniadio et du Lac Rose se connectent pour agir ensemble.</p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row">
              <Button to="/adherer" variant="light" size="lg">Rejoindre le réseau<ArrowRight className="h-5 w-5" aria-hidden /></Button>
              <Button to="/annuaire" variant="ghost" size="lg">Explorer l'Annuaire</Button>
            </div>
          </div>
          <div className="relative">
            <img src={heroImage} alt="" className="aspect-[4/3] w-full rounded-3xl object-cover shadow-lift ring-1 ring-white/10" />
            <div className="absolute -bottom-6 left-4 right-4 flex items-center gap-3 rounded-2xl bg-white p-4 text-navy shadow-lift sm:left-auto sm:right-6 sm:w-80">
              <span className="icon-tile"><MapPin className="h-5 w-5" aria-hidden /></span>
              <p className="text-sm leading-snug"><strong className="block font-heading text-base">Le réseau des deux pôles</strong>Annuaire, cartographie, commissions et événements.</p>
            </div>
          </div>
        </Container>
      </section>

      <EventBand />

      {/* Piliers */}
      <Section>
        <SectionHeading eyebrow="Notre mission" title="Connecter · Coopérer · Agir" intro="Trois façons de prendre part à la vie des pôles urbains de Diamniadio et du Lac Rose." />
        <div className="grid gap-5 md:grid-cols-3">
          {PILLARS.map((p) => (
            <PhotoCard key={p.verb} to={p.to} image={p.image} alt={p.alt} accent={p.accent} icon={p.icon} title={p.verb} cta={p.cta} compact>{p.text}</PhotoCard>))}
        </div>
      </Section>

      {/* Les deux pôles */}
      <Section tone="offwhite">
        <SectionHeading eyebrow="Le territoire" title="Deux pôles, un même territoire" action={<Button to="/cartographie" variant="secondary"><Map className="h-4 w-4" aria-hidden />Ouvrir la Cartographie</Button>} />
        <div className="grid gap-5 md:grid-cols-2">
          {[
            { name: "Diamniadio", pole: "DIAMNIADIO", description: "Pôle urbain en plein essor", accent: "bg-green", image: diamniadioImage,
              alt: "Vue aérienne du pôle urbain de Diamniadio au coucher du soleil" },
            { name: "Lac Rose", pole: "LAC_ROSE", description: "Territoire touristique et culturel", accent: "bg-gold", image: lacRoseImage,
              alt: "Vue aérienne d'un lac aux eaux roses" },
          ].map((p) => (
            <PhotoCard key={p.pole} to={`/cartographie?pole=${p.pole}`} image={p.image} alt={p.alt} accent={p.accent} icon={MapPin} title={p.name}
              cta="Voir sur la carte">{p.description}</PhotoCard>))}
        </div>
      </Section>

      {/* Outils */}
      <Section>
        <SectionHeading eyebrow="Les outils du réseau" title="Trouver, situer, se rencontrer" />
        <div className="grid gap-5 md:grid-cols-3">
          <FeatureCard icon={UsersRound} title="L'Annuaire du réseau" to="/annuaire" cta="Explorer l'Annuaire">Recherchez un acteur par secteur, collège, pôle ou commission.</FeatureCard>
          <FeatureCard icon={Map} title="La Cartographie du Hub" to="/cartographie" cta="Ouvrir la carte">Situez institutions, entreprises, équipements et services sur la carte.</FeatureCard>
          <FeatureCard icon={CalendarDays} title="Les rendez-vous du réseau" to="/evenements" cta="Voir les événements">After Work Connect, commissions, visites et Grand Week-End du Pôle.</FeatureCard>
        </div>
      </Section>

      {/* Commissions */}
      <Section tone="offwhite">
        <SectionHeading eyebrow="Coopérer" title="Les commissions" intro="Huit espaces de travail thématiques ouverts aux membres du réseau."
          action={<Button to="/nos-actions" variant="secondary">Découvrir nos actions<ArrowRight className="h-4 w-4" aria-hidden /></Button>} />
        <Commissions />
      </Section>

      {/* Pour qui */}
      <Section>
        <SectionHeading eyebrow="Pour qui ?" title="Un réseau ouvert à tous les acteurs du territoire" center />
        <ul className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
          {PROFILES.map((p) => (
            <li key={p.name} className="card flex min-w-0 flex-col items-center gap-2.5 p-4 text-center sm:flex-row sm:gap-4 sm:p-5 sm:text-left">
              <span className="icon-tile shrink-0"><p.icon className="h-5 w-5" aria-hidden /></span>
              <span className="min-w-0 break-words text-[15px] font-semibold leading-snug [hyphens:auto] sm:text-base">{p.name}</span>
            </li>))}
        </ul>
      </Section>

      <CtaBand title="Devenez membre fondateur" text="Rejoignez les premiers acteurs du réseau et prenez part à son lancement.">
        <Button to="/adherer" variant="light" size="lg">Adhérer au réseau<ArrowRight className="h-5 w-5" aria-hidden /></Button>
        <Button to="/contact" variant="ghost" size="lg">Nous contacter</Button>
      </CtaBand>
    </>
  );
}
