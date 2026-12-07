import { Download, MailWarning, RefreshCw, Send, Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import { Async } from "../../components/ui/Async";
import { useAsync } from "../../hooks/useAsync";
import { coordApi, participantsXlsxUrl, type AnnouncementAction, type AnnouncementBoard, type AnnouncementMessage } from "../../services/coordination";
import { apiErrorMessage } from "../../utils/errors";

type Notice = { ok: boolean; text: string } | null;
const btn = "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-lg px-4 font-semibold transition-colors disabled:opacity-50";
const btnPrimary = `${btn} bg-green text-white hover:bg-green-2`;
const btnSecondary = `${btn} border border-navy/20 bg-white text-navy hover:bg-offwhite`;
const fmt = (iso: string) => new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Dakar" }).format(new Date(iso));

/** Message unique à toutes les personnes inscrites au Grand Week-End (ex. report de l'événement) : rédaction, test, envoi, suivi. */
export function ParticipantMessagePanel() {
  const q = useAsync(() => coordApi.announcements(), []);
  const [notice, setNotice] = useState<Notice>(null);
  const done = (n: Notice) => { setNotice(n); q.retry(); };
  return <Async state={q}>{(d) => d && <Board d={d} notice={notice} onDone={done} />}</Async>;
}

function Board({ d, notice, onDone }: { d: AnnouncementBoard; notice: Notice; onDone: (n: Notice) => void }) {
  const draft = d.messages.find((m) => m.status === "draft");
  return (
    <section className="rounded-2xl border border-navy/10 bg-white p-5 shadow-sm sm:p-6" aria-labelledby="pm-title">
      <h2 id="pm-title" className="flex items-center gap-2 text-xl"><MailWarning className="h-5 w-5 text-green" aria-hidden />Message aux participants</h2>
      <p className="mt-1 text-navy/70">
        Un seul e-mail par adresse, envoyé à toutes les personnes ayant un dossier pour le Grand Week-End (inscriptions, Business Connect,
        stands, presse, bénévoles, Awards, Gala, contacts des quotas d'invités), hors dossiers refusés ou annulés :
        <strong className="text-navy"> {d.recipients} adresse{d.recipients > 1 ? "s" : ""}</strong> aujourd'hui.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <a href={participantsXlsxUrl()} className={btnSecondary}><Download className="h-4 w-4" aria-hidden />Liste de secours des inscrits (Excel)</a>
        <p className="text-sm text-navy/60">Toujours à jour : le fichier est recréé à chaque téléchargement. Données personnelles : ne pas diffuser.</p>
      </div>
      {notice && <p role="status" className={`mt-4 rounded-xl border p-4 font-semibold ${notice.ok ? "border-green/30 bg-green/5 text-green" : "border-red-300 bg-red-50 text-red-900"}`}>{notice.text}</p>}
      <Editor key={draft?.id ?? "new"} d={d} draft={draft} onDone={onDone} />
      {d.messages.filter((m) => m.status !== "draft").map((m) => <Sent key={m.id} m={m} onDone={onDone} />)}
    </section>
  );
}

function Editor({ d, draft, onDone }: { d: AnnouncementBoard; draft?: AnnouncementMessage; onDone: (n: Notice) => void }) {
  const [subject, setSubject] = useState(draft?.subject ?? d.default_subject);
  const [body, setBody] = useState(draft?.body ?? d.default_body);
  const [busy, setBusy] = useState(false);
  const changed = !draft || draft.subject !== subject.trim() || draft.body !== body.trim();
  const run = async (fn: () => Promise<{ detail?: string }>, ok: string) => {
    setBusy(true);
    try { const r = await fn(); onDone({ ok: true, text: r.detail ?? ok }); }
    catch (e) { onDone({ ok: false, text: apiErrorMessage(e) }); }
    finally { setBusy(false); }
  };
  const save = () => run(() => (draft ? coordApi.announcementAct(draft.id, "modifier", { subject, body }) : coordApi.announcementCreate({ subject, body })),
    "Brouillon enregistré. Envoyez-vous maintenant un test.");
  const act = (a: AnnouncementAction, ok: string) => draft && run(() => coordApi.announcementAct(draft.id, a), ok);
  const send = () => {
    if (window.confirm(`Envoyer « ${draft?.subject} » à ${d.recipients} adresse(s) ? L'envoi ne peut pas être annulé.`)) act("envoyer", "Envoi lancé.");
  };
  return (
    <div className="mt-5 space-y-4">
      <div><label htmlFor="pm-subject" className="mb-1.5 block font-semibold">Objet</label>
        <input id="pm-subject" className="field" maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} /></div>
      <div><label htmlFor="pm-body" className="mb-1.5 block font-semibold">Message</label>
        <textarea id="pm-body" className="field min-h-[180px]" value={body} onChange={(e) => setBody(e.target.value)} />
        <p className="mt-1 text-sm text-navy/60">« Bonjour [nom], » est ajouté au début, la signature Urban Hub Connect et le lien d'assistance à la fin.</p></div>
      <div className="flex flex-wrap gap-2">
        {changed && <button disabled={busy} onClick={save} className={btnPrimary}>Enregistrer le brouillon</button>}
        {draft && !changed && (
          <>
            <button disabled={busy} onClick={() => act("test", "Test envoyé.")} className={btnSecondary}><Send className="h-4 w-4" aria-hidden />M'envoyer un test ({d.test_email})</button>
            <button disabled={busy || !draft.test_sent_at} onClick={send} className={btnPrimary} title={draft.test_sent_at ? "" : "Envoyez-vous d'abord un test"}>
              Envoyer à {d.recipients} adresse{d.recipients > 1 ? "s" : ""}</button>
            <button disabled={busy} onClick={() => window.confirm("Supprimer ce brouillon ?") && act("supprimer", "Brouillon supprimé.")} className={`${btn} text-red-800 hover:bg-red-50`}>
              <Trash2 className="h-4 w-4" aria-hidden />Supprimer</button>
          </>)}
      </div>
      {draft && !changed && (draft.test_sent_at
        ? <p className="text-sm text-navy/70">Test envoyé le {fmt(draft.test_sent_at)} : relisez-le dans votre boîte avant de lancer l'envoi.</p>
        : <p className="text-sm text-navy/70">Étape suivante : envoyez-vous un test, puis lancez l'envoi.</p>)}
    </div>
  );
}

function Sent({ m, onDone }: { m: AnnouncementMessage; onDone: (n: Notice) => void }) {
  const [busy, setBusy] = useState(false);
  const s = m.stats;
  const act = async (a: AnnouncementAction) => {
    setBusy(true);
    try { const r = await coordApi.announcementAct(m.id, a); onDone({ ok: true, text: r.detail ?? "Fait." }); }
    catch (e) { onDone({ ok: false, text: apiErrorMessage(e) }); }
    finally { setBusy(false); }
  };
  return (
    <article className="mt-6 rounded-xl border border-navy/10 bg-offwhite p-4">
      <p className="font-semibold">{m.subject}</p>
      <p className="text-sm text-navy/70">{m.status_label}{m.started_at && ` · lancé le ${fmt(m.started_at)}`}{m.created_by && ` par ${m.created_by}`}{m.finished_at && ` · terminé le ${fmt(m.finished_at)}`}</p>
      <dl className="mt-3 grid grid-cols-4 gap-2 text-center">
        {([["Destinataires", s.total], ["Envoyés", s.sent], ["En attente", s.pending], ["Échecs", s.failed]] as const).map(([k, v]) => (
          <div key={k} className="rounded-lg bg-white p-2"><dt className="text-xs text-navy/60">{k}</dt><dd className="font-heading text-lg font-bold">{v}</dd></div>))}
      </dl>
      {s.pending > 0 && <p className="mt-2 text-sm text-navy/70">Les e-mails partent par lots d'environ 45, toutes les 15 minutes.</p>}
      {!!m.failures.length && (
        <details className="mt-2 text-sm"><summary className="cursor-pointer font-semibold text-red-800">Voir les adresses en échec</summary>
          <ul className="mt-1 space-y-0.5">{m.failures.map((f) => <li key={f.email}>{f.email} · {f.error}</li>)}</ul></details>)}
      <div className="mt-3 flex flex-wrap gap-2">
        <button disabled={busy} onClick={() => act("completer")} className={btnSecondary}><UserPlus className="h-4 w-4" aria-hidden />Ajouter les nouveaux inscrits</button>
        {s.failed > 0 && <button disabled={busy} onClick={() => act("relancer")} className={btnSecondary}><RefreshCw className="h-4 w-4" aria-hidden />Réessayer les échecs</button>}
      </div>
    </article>
  );
}
