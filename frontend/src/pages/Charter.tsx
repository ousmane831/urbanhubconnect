import { CheckCircle2, Download, Eraser, FileText, PenLine, Printer, Send, Upload, XCircle } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type PointerEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ErrorMessage, SuccessMessage } from "../components/forms/FormMessage";
import { Container } from "../components/ui/Container";
import { ErrorState, Loading } from "../components/ui/States";
import { useAsync } from "../hooks/useAsync";
import { useSeo } from "../hooks/useSeo";
import {
  charterReadingUrl, charterSignedUrl, getCharter, refuseCharter, renewCharter, sendCharterPaper, signCharter, startCharterOnSite,
  type CharterState,
} from "../services/api";
import { apiErrorMessage } from "../utils/errors";
import { NotFound } from "./ErrorPage";

/** Texte de la Charte : « ## » intertitre, « - » puce, **gras**. */
function CharterText({ body }: { body: string }) {
  const bold = (t: string) => t.split("**").map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : p));
  return (
    <div className="space-y-3 text-[15px] leading-relaxed">
      {body.split(/\n{2,}/).map((block, i) => {
        const lines = block.split("\n").filter(Boolean);
        const title = lines[0]?.startsWith("## ") ? lines.shift()!.slice(3) : null;
        const bullets = lines.filter((l) => l.startsWith("- "));
        const text = lines.filter((l) => !l.startsWith("- "));
        return (
          <section key={i}>
            {title && <h2 className="mb-1.5 mt-4 text-lg text-green">{title}</h2>}
            {text.map((l) => <p key={l} className="mb-1.5">{bold(l)}</p>)}
            {!!bullets.length && <ul className="list-disc space-y-1 pl-5">{bullets.map((l) => <li key={l}>{bold(l.slice(2))}</li>)}</ul>}
          </section>);
      })}
    </div>
  );
}

/** Signature tracée au doigt ou à la souris. */
function SignaturePad({ onChange }: { onChange: (dataUrl: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const drawn = useRef(false);  // un trait existe (référence : à jour même avant le prochain rendu)
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (ctx) { ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.strokeStyle = "#0E2240"; }
  }, []);
  const point = (e: PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return [(e.clientX - r.left) * (e.currentTarget.width / r.width), (e.clientY - r.top) * (e.currentTarget.height / r.height)] as const;
  };
  const down = (e: PointerEvent<HTMLCanvasElement>) => {
    const ctx = e.currentTarget.getContext("2d"); if (!ctx) return;
    e.currentTarget.setPointerCapture(e.pointerId); drawing.current = true;
    const [x, y] = point(e); ctx.beginPath(); ctx.moveTo(x, y);
  };
  const move = (e: PointerEvent<HTMLCanvasElement>) => {
    if (!drawing.current) return;
    const ctx = e.currentTarget.getContext("2d"); if (!ctx) return;
    const [x, y] = point(e); ctx.lineTo(x, y); ctx.stroke(); drawn.current = true;
  };
  const up = () => {
    if (!drawing.current) return;
    drawing.current = false;
    if (canvas.current && drawn.current) onChange(canvas.current.toDataURL("image/png"));
  };
  const clear = () => {
    const c = canvas.current, ctx = c?.getContext("2d");
    if (c && ctx) ctx.clearRect(0, 0, c.width, c.height);
    drawn.current = false; onChange("");
  };
  return (
    <div>
      <canvas ref={canvas} width={600} height={200} aria-label="Zone de signature : tracez votre signature au doigt ou à la souris"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        className="h-40 w-full touch-none rounded-lg border-2 border-dashed border-navy/25 bg-white" />
      <button type="button" onClick={clear} className="mt-2 inline-flex min-h-[40px] items-center gap-2 rounded-lg border border-navy/20 px-3 text-sm font-semibold hover:bg-offwhite">
        <Eraser className="h-4 w-4" aria-hidden />Effacer</button>
    </div>
  );
}

function SignForm({ token, c, onDone }: { token: string; c: CharterState; onDone: (s: CharterState, msg: string) => void }) {
  const [f, setF] = useState({ name: c.name, organization: c.organization, function: "", college: "", typed: "" });
  const [mode, setMode] = useState<"draw" | "type">("draw");
  const [image, setImage] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setErrors({});
    try {
      const r = await signCharter(token, { name: f.name, organization: f.organization, function: f.function, college: f.college, accepted,
        signature_image: mode === "draw" ? image : "", signature_typed: mode === "type" ? f.typed : "" });
      onDone(r, r.detail);
    } catch (err) {
      const data = (err as { response?: { data?: Record<string, string[] | string> } })?.response?.data;
      if (data && typeof data === "object" && !("detail" in data)) setErrors(Object.fromEntries(Object.entries(data).map(([k, v]) => [k, String(Array.isArray(v) ? v[0] : v)])));
      else setErrors({ detail: apiErrorMessage(err) });
    } finally { setBusy(false); }
  };
  const field = (k: "name" | "organization" | "function" | "college", label: string, req = false) => (
    <div><label htmlFor={`ch-${k}`} className="mb-1.5 block font-semibold">{label}{req && <span className="text-red-700" aria-hidden> *</span>}</label>
      <input id={`ch-${k}`} className="field" value={f[k]} onChange={set(k)} aria-invalid={!!errors[k]} aria-describedby={errors[k] ? `ch-${k}-err` : undefined} />
      {errors[k] && <p id={`ch-${k}-err`} role="alert" className="mt-1 text-sm font-semibold text-red-700">{errors[k]}</p>}</div>);
  return (
    <form onSubmit={submit} noValidate className="card space-y-5 p-5 sm:p-7">
      <h2 className="flex items-center gap-2 text-xl"><PenLine className="h-5 w-5 text-green" aria-hidden />Signer en ligne</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        {field("name", "Nom et prénom du signataire", true)}{field("organization", "Organisation")}
        {field("function", "Fonction")}{c.kind === "network" && field("college", "Collège, si connu")}
      </div>
      <fieldset>
        <legend className="mb-2 font-semibold">Signature</legend>
        <div className="mb-3 grid grid-cols-2 gap-2">
          {(["draw", "type"] as const).map((m) => (
            <label key={m} className={`flex min-h-[44px] cursor-pointer items-center justify-center rounded-lg border-2 text-sm font-semibold ${mode === m ? "border-green bg-green/5 text-green" : "border-navy/15"}`}>
              <input type="radio" name="mode" className="sr-only" checked={mode === m} onChange={() => setMode(m)} />
              {m === "draw" ? "Tracer au doigt" : "Saisir mon nom"}</label>))}
        </div>
        {mode === "draw" ? <SignaturePad onChange={setImage} />
          : <><label htmlFor="ch-typed" className="sr-only">Nom saisi comme signature</label>
            <input id="ch-typed" className="field font-heading text-lg italic" placeholder="Prénom Nom" value={f.typed} onChange={set("typed")} /></>}
        {errors.signature && <p role="alert" className="mt-1 text-sm font-semibold text-red-700">{errors.signature}</p>}
      </fieldset>
      <div>
        <label className="flex items-start gap-3"><input type="checkbox" className="mt-1 h-5 w-5 accent-green" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
          <span>J'ai lu la Charte et je souscris à ses principes. <span className="text-red-700" aria-hidden>*</span></span></label>
        {errors.accepted && <p role="alert" className="ml-8 mt-1 text-sm font-semibold text-red-700">{errors.accepted}</p>}
      </div>
      <p className="text-sm text-navy/60">La date et l'heure de signature sont enregistrées automatiquement. Vous recevez le PDF signé par e-mail.</p>
      {errors.detail && <ErrorMessage>{errors.detail}</ErrorMessage>}
      <button disabled={busy} className="inline-flex min-h-[52px] w-full items-center justify-center gap-2 rounded-lg bg-green px-6 text-lg font-semibold text-white hover:bg-green-2 disabled:opacity-60 sm:w-auto">
        {busy ? "Signature…" : "Signer la Charte"}</button>
    </form>
  );
}

function PaperOption({ token, onDone }: { token: string; onDone: (s: CharterState, msg: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (!file) return setError("Choisissez la photo ou le PDF de la Charte signée.");
    setBusy(true); setError("");
    try { const r = await sendCharterPaper(token, file); onDone(r, r.detail); }
    catch (e) { setError(apiErrorMessage(e)); }
    finally { setBusy(false); }
  };
  return (
    <details className="card p-5 sm:p-7">
      <summary className="cursor-pointer font-semibold">Je préfère signer sur papier, avec le cachet de mon organisation</summary>
      <ol className="mt-4 list-decimal space-y-2 pl-5 text-navy/80">
        <li>Imprimez le PDF : <a className="link" href={charterReadingUrl(token)} target="_blank" rel="noopener noreferrer"><Printer className="mr-1 inline h-4 w-4" aria-hidden />Charte à imprimer</a></li>
        <li>Signez-le et apposez le cachet, puis déposez la photo ou le scan (PDF, JPG ou PNG) :</li>
      </ol>
      <div className="mt-3 flex flex-col gap-3 sm:flex-row">
        <input type="file" accept="application/pdf,image/jpeg,image/png" className="field py-2" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-label="Charte signée (PDF, JPG ou PNG)" />
        <button type="button" onClick={send} disabled={busy} className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-lg border border-navy/20 px-5 font-semibold hover:bg-offwhite disabled:opacity-60">
          <Upload className="h-4 w-4" aria-hidden />Déposer</button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm font-semibold text-red-700">{error}</p>}
      <p className="mt-2 text-sm text-navy/60">La Coordination valide la version déposée, puis vous confirme sa réception.</p>
    </details>
  );
}

/** Page de signature d'une Charte (lien personnel, sans compte). Page non référencée. */
export default function Charter() {
  const { token = "" } = useParams();
  useSeo("Charte à signer – Urban Hub Connect", "Signature en ligne de la Charte.", undefined, true);
  const q = useAsync(() => getCharter(token), [token]);
  const [state, setState] = useState<CharterState | null>(null);
  const [notice, setNotice] = useState("");
  if (q.notFound) return <NotFound />;
  if (q.loading) return <Loading />;
  const c = state ?? q.data;
  if (!c) return <Container className="py-16"><ErrorState message={q.error ?? "Charte indisponible."} onRetry={q.retry} /></Container>;
  const done = (s: CharterState, msg: string) => { setState(s); setNotice(msg); window.scrollTo?.({ top: 0, behavior: "smooth" }); };
  const open = c.status === "sent" || c.status === "to_sign";

  return (
    <div className="bg-offwhite py-8 sm:py-12">
      <Container className="max-w-3xl space-y-6">
        {notice && <SuccessMessage>{notice}</SuccessMessage>}
        <article className="card p-5 sm:p-8">
          <p className="text-sm font-bold uppercase tracking-[0.16em] text-green">Version {c.version} · {new Date(`${c.published_on}T12:00:00Z`).toLocaleDateString("fr-FR")}</p>
          <h1 className="mt-2 text-3xl sm:text-4xl">{c.title}</h1>
          {c.subtitle && <p className="mt-1 text-navy/70">{c.subtitle}</p>}
          <a href={charterReadingUrl(token)} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-2 text-sm font-semibold text-green hover:underline">
            <FileText className="h-4 w-4" aria-hidden />Version PDF</a>
          <div className="mt-6"><CharterText body={c.body} /></div>
          {c.mention && !c.body.includes(c.mention) && <p className="mt-4 italic text-navy/75">{c.mention}</p>}
          <p className="mt-6 rounded-lg bg-offwhite p-4 font-semibold">{c.formula}</p>
        </article>

        {c.status === "signed" && (
          <div className="card space-y-3 p-5 sm:p-7">
            <p className="flex items-center gap-2 text-lg font-semibold text-green"><CheckCircle2 className="h-5 w-5" aria-hidden />Charte signée{c.signed_at ? ` le ${new Date(c.signed_at).toLocaleDateString("fr-FR")}` : ""} · {c.reference}</p>
            {c.countersigned && <p className="text-navy/75">Contre-signée par Urban Hub Connect.</p>}
            <a href={charterSignedUrl(token)} className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-green px-5 font-semibold text-white hover:bg-green-2"><Download className="h-4 w-4" aria-hidden />Télécharger le PDF signé</a>
          </div>)}
        {c.status === "paper" && <p className="card p-5 font-semibold">Votre version papier est déposée : la Coordination la valide.</p>}
        {c.status === "refused" && <p className="card flex items-center gap-2 p-5 font-semibold"><XCircle className="h-5 w-5 text-red-700" aria-hidden />Vous avez indiqué ne pas souhaiter signer cette Charte.</p>}
        {c.status === "expired" && <ExpiredLink token={token} />}

        {open && (
          <>
            <SignForm token={token} c={c} onDone={done} />
            <PaperOption token={token} onDone={done} />
            <button type="button" onClick={async () => { if (window.confirm("Indiquer que vous ne souhaitez pas signer cette Charte ? Vous ne recevrez plus de relance.")) { const r = await refuseCharter(token); done(r, r.detail); } }}
              className="text-sm font-semibold text-navy/60 underline underline-offset-4 hover:text-navy">Je ne souhaite pas signer</button>
          </>)}
      </Container>
    </div>
  );
}

function ExpiredLink({ token }: { token: string }) {
  const [msg, setMsg] = useState("");
  return (
    <div className="card space-y-3 p-5 sm:p-7">
      <p className="font-semibold">Ce lien a expiré.</p>
      {msg ? <SuccessMessage>{msg}</SuccessMessage> : (
        <button type="button" onClick={async () => setMsg(await renewCharter(token))} className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-green px-5 font-semibold text-white hover:bg-green-2">
          <Send className="h-4 w-4" aria-hidden />Recevoir un nouveau lien</button>)}
    </div>
  );
}

/** Signature sur place (lancement du 11 décembre) : lien court ou QR code affiché à l'accueil. */
export function CharterOnSite() {
  useSeo("Signer la Charte – Urban Hub Connect", "Signez la Charte d'Urban Hub Connect depuis votre téléphone.");
  const navigate = useNavigate();
  const [f, setF] = useState({ name: "", email: "", organization: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try { navigate(`/charte/${await startCharterOnSite(f)}`); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(false); }
  };
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="bg-offwhite py-10 sm:py-14">
      <Container className="max-w-xl">
        <form onSubmit={submit} noValidate className="card space-y-4 p-6 sm:p-8">
          <p className="text-sm font-bold uppercase tracking-[0.16em] text-green">Lancement officiel · The Ground, Diamniadio</p>
          <h1 className="text-3xl">Signer la Charte d'Urban Hub Connect</h1>
          <p className="text-navy/75">Indiquez votre nom et votre adresse e-mail : vous lirez la Charte, puis la signerez sur cet écran. Le PDF signé vous est envoyé par e-mail.</p>
          <div><label htmlFor="os-name" className="mb-1.5 block font-semibold">Nom et prénom *</label><input id="os-name" className="field" value={f.name} onChange={set("name")} autoComplete="name" /></div>
          <div><label htmlFor="os-mail" className="mb-1.5 block font-semibold">E-mail *</label><input id="os-mail" type="email" className="field" value={f.email} onChange={set("email")} autoComplete="email" /></div>
          <div><label htmlFor="os-org" className="mb-1.5 block font-semibold">Organisation</label><input id="os-org" className="field" value={f.organization} onChange={set("organization")} autoComplete="organization" /></div>
          {error && <ErrorMessage>{error}</ErrorMessage>}
          <button disabled={busy} className="inline-flex min-h-[52px] w-full items-center justify-center rounded-lg bg-green px-6 text-lg font-semibold text-white hover:bg-green-2 disabled:opacity-60">Lire et signer la Charte</button>
          <p className="text-sm text-navy/60">La signature de la Charte ne remplace pas le bulletin d'adhésion et ne vaut ni admission, ni attribution du statut de membre fondateur.</p>
        </form>
      </Container>
    </div>
  );
}
