import axios from "axios";

// Session côté serveur (cookie HttpOnly) + protection CSRF : aucun jeton n'est stocké dans le navigateur.
const api = axios.create({
  baseURL: `${import.meta.env.VITE_API_URL ?? "/api"}/coordination`,
  withCredentials: true, withXSRFToken: true, xsrfCookieName: "csrftoken", xsrfHeaderName: "X-CSRFToken", timeout: 15000,
});
api.interceptors.response.use((r) => r, (e) => {
  const url: string = e.config?.url ?? "";
  if ([401, 403].includes(e.response?.status) && !url.includes("login") && !url.includes("csrf")) window.dispatchEvent(new Event("coord-expired"));
  return Promise.reject(e);
});

export interface Me { username: string; name: string; role: string }
export interface Summary { queues: { kind: string; label: string; count: number }[]; stats: { label: string; value: number }[]; to_handle: number }
export interface ActionDef {
  id: string; label: string; tone: "primary" | "danger" | "neutral";
  form?: "payment" | "category" | "complement"; amount?: number | null; options?: { value: string; label: string }[];
}
export interface QueueItem { id: number; title: string; subtitle: string; created_at: string; state: string | null; details: [string, string][]; actions: ActionDef[] }
export interface ContentItem { id: number; title: string; state: string; actions: ActionDef[]; admin_url: string }

export interface BcParticipant {
  id: number; reference: string; name: string; organization: string; job_title: string; offers: string; needs: string; objective: string;
  slots: number[]; days: string[]; status: string; meetings: number;
}
export interface BcMeeting {
  id: number; first: number; second: number; first_name: string; second_name: string; slot: number; slot_label: string; table: string;
  status: "proposed" | "confirmed" | "cancelled"; status_label: string; conflicts: string[];
}
export interface BcBoard { slots: { id: number; label: string; published: boolean }[]; participants: BcParticipant[]; meetings: BcMeeting[] }
type BcResult = { detail: string; board?: BcBoard };

export interface CharterRow {
  id: number; reference: string; charter: string; kind: string; name: string; organization: string; email: string; source: string;
  status: string; status_label: string; sent_at: string | null; signed_at: string | null; reminded: boolean; countersigned: boolean;
  has_pdf: boolean; has_paper: boolean;
}

// ---------- Facturation (Coordination et rôle Finance) ----------
export interface BillingReceipt { id: number; number: string; kind: string; amount_fcfa: number; final: boolean; issued_at: string; sent: boolean; method: string; replaces: string }
export interface BillingPayment {
  id: number; amount_fcfa: number; method: string; status: string; status_label: string; transaction_ref: string; paid_on: string;
  has_proof: boolean; receipts: BillingReceipt[];
}
export interface BillingInvoice {
  id: number; number: string; kind: string; status: string; status_label: string; payer_name: string; payer_organization: string;
  payer_email: string; object: string; amount_fcfa: number; paid_fcfa: number; due_fcfa: number; dossier_ref: string; due_date: string | null;
  issued_at: string; sent: boolean; payments?: BillingPayment[];
}
export interface BillingBoard {
  overview: { paid_today: number; unpaid_count: number; unpaid_fcfa: number; due_soon: number; to_check: number; last_invoice: number };
  invoices: BillingInvoice[]; statuses: { value: string; label: string }[]; methods: { value: string; label: string }[]; can_read_log: boolean;
}
type BillingResult = { detail: string; invoice: BillingInvoice };
export const billingFileUrl = (kind: "facture" | "recu" | "justificatif", id: number) =>
  `${import.meta.env.VITE_API_URL ?? "/api"}/coordination/facturation/fichier/${kind}/${id}/`;
export const billingExportUrl = () => `${import.meta.env.VITE_API_URL ?? "/api"}/coordination/facturation/export.csv`;

export interface AnnouncementMessage {
  id: number; subject: string; body: string; status: "draft" | "sending" | "done"; status_label: string;
  test_sent_at: string | null; started_at: string | null; finished_at: string | null; created_by: string;
  stats: { total: number; sent: number; failed: number; pending: number }; failures: { email: string; error: string }[];
  detail?: string;
}
export interface AnnouncementBoard { recipients: number; default_subject: string; default_body: string; test_email: string; messages: AnnouncementMessage[] }
export type AnnouncementAction = "modifier" | "test" | "envoyer" | "completer" | "relancer" | "supprimer";

export const participantsXlsxUrl = () => `${import.meta.env.VITE_API_URL ?? "/api"}/coordination/message-participants/inscrits.xlsx`;

export const coordApi = {
  announcements: () => api.get<AnnouncementBoard>("/message-participants/").then((r) => r.data),
  announcementCreate: (body: { subject: string; body: string }) => api.post<AnnouncementMessage>("/message-participants/", body).then((r) => r.data),
  announcementAct: (id: number, action: AnnouncementAction, body: { subject?: string; body?: string } = {}) =>
    api.post<AnnouncementMessage>(`/message-participants/${id}/${action}/`, body).then((r) => r.data),
  billing: (status = "", q = "") => api.get<BillingBoard>("/facturation/", { params: { ...(status ? { etat: status } : {}), ...(q ? { q } : {}) } }).then((r) => r.data),
  billingCreate: (body: Record<string, string>) => api.post<BillingResult>("/facturation/", body).then((r) => r.data),
  billingInvoice: (id: number) => api.get<BillingInvoice>(`/facturation/factures/${id}/`).then((r) => r.data),
  billingPay: (id: number, form: FormData) => api.post<BillingResult>(`/facturation/factures/${id}/paiement/`, form).then((r) => r.data),
  billingInvoiceAct: (id: number, action: "renvoyer" | "annuler", body: Record<string, string> = {}) =>
    api.post<BillingResult>(`/facturation/factures/${id}/${action}/`, body).then((r) => r.data),
  billingCheck: (paymentId: number, action: "confirmer" | "rejeter", reason = "") =>
    api.post<BillingResult>(`/facturation/paiements/${paymentId}/${action}/`, { reason }).then((r) => r.data),
  billingRefund: (paymentId: number, reason: string) => api.post<BillingResult>(`/facturation/paiements/${paymentId}/rembourser/`, { reason }).then((r) => r.data),
  billingReceiptAct: (id: number, action: "rectifier" | "renvoyer", body: Record<string, string> = {}) =>
    api.post<BillingResult>(`/facturation/recus/${id}/${action}/`, body).then((r) => r.data),
  billingJournal: () => api.get<{ at: string; user: string; action: string; detail: string }[]>("/facturation/journal/").then((r) => r.data),
  charters: (status = "") => api.get<{ rows: CharterRow[]; counts: Record<string, number>; sign_url: string }>("/chartes/", { params: status ? { etat: status } : undefined }).then((r) => r.data),
  charterSend: (body: { kind: string; name: string; email: string; organization: string }) => api.post<{ detail: string }>("/chartes/", body).then((r) => r.data.detail),
  charterAct: (id: number, action: string) => api.post<{ detail: string }>(`/chartes/${id}/${action}/`).then((r) => r.data.detail),
  bcBoard: () => api.get<BcBoard>("/business-connect/").then((r) => r.data),
  bcCreate: (body: { first: number; second: number; slot: number; table: string }) => api.post<BcResult>("/business-connect/meetings/", body).then((r) => r.data),
  bcConfirm: (id: number) => api.post<BcResult>(`/business-connect/meetings/${id}/confirm/`).then((r) => r.data),
  bcRelease: (id: number) => api.post<BcResult>(`/business-connect/meetings/${id}/release/`).then((r) => r.data),
  bcAgenda: (id: number) => api.post<BcResult>(`/business-connect/agenda/${id}/`).then((r) => r.data),
  csrf: () => api.get("/csrf/"),
  login: (username: string, password: string) => api.post<Me>("/login/", { username, password }).then((r) => r.data),
  logout: () => api.post("/logout/"),
  me: () => api.get<Me>("/me/").then((r) => r.data),
  summary: () => api.get<Summary>("/summary/").then((r) => r.data),
  queue: (kind: string, search?: string) =>
    api.get<{ label: string; items: QueueItem[] }>(`/queue/${kind}/`, { params: search ? { search } : undefined }).then((r) => r.data),
  act: (kind: string, id: number, action: string, data: Record<string, string> = {}) => api.post<{ detail: string }>(`/queue/${kind}/${id}/${action}/`, data).then((r) => r.data.detail),
  content: () => api.get<{ articles: ContentItem[]; events: ContentItem[] }>("/content/").then((r) => r.data),
  contentAct: (kind: string, id: number, action: string) => api.post<{ detail: string }>(`/content/${kind}/${id}/${action}/`).then((r) => r.data.detail),
  checkin: (body: ({ code: string } | { id: number }) & { point?: "site" | "gala" }) => api.post<CheckinResult>("/checkin/", body).then((r) => r.data),
  checkinSearch: (q: string) => api.get<CheckinPerson[]>("/checkin/search/", { params: { q } }).then((r) => r.data),
  checkinResend: (id: number) => api.post<{ detail: string }>("/checkin/resend/", { id }).then((r) => r.data.detail),
  checkinReissue: (id: number) => api.post<{ detail: string }>("/checkin/reissue/", { id }).then((r) => r.data.detail),
  checkinCancel: (id: number) => api.post<{ detail: string }>("/checkin/cancel/", { id }).then((r) => r.data.detail),
  checkinUnsent: () => api.get<CheckinPerson[]>("/checkin/unsent/").then((r) => r.data),
  checkinStats: () => api.get<CheckinStats>("/checkin/stats/").then((r) => r.data),
  badgesPrint: (onlyNew: boolean, category = "") =>
    api.get<BadgePrintList>("/badges/print/", { params: { ...(onlyNew ? { nouveaux: 1 } : {}), ...(category ? { categorie: category } : {}) } }).then((r) => r.data),
  badgesPrinted: (ids: number[]) => api.post<{ detail: string }>("/badges/printed/", { ids }).then((r) => r.data.detail),
  campaigns: () => api.get<CampaignOverview>("/campaigns/").then((r) => r.data),
  campaignContacts: (search: string) => api.get<CampaignContact[]>("/campaigns/contacts/", { params: search ? { search } : undefined }).then((r) => r.data),
  campaignImport: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.post<ImportResult>("/campaigns/contacts/import/", form, { timeout: 60000 }).then((r) => r.data);
  },
  campaignRemoveContact: (id: number) => api.post<{ detail: string }>(`/campaigns/contacts/${id}/remove/`).then((r) => r.data.detail),
  campaignPreview: (data: Partial<CampaignInput>) => api.post<CampaignPreview>("/campaigns/preview/", data).then((r) => r.data),
  campaignSave: (data: CampaignInput, id?: number) =>
    (id ? api.put<Campaign>(`/campaigns/${id}/`, data) : api.post<Campaign>("/campaigns/new/", data)).then((r) => r.data),
  campaignAct: (id: number, action: string, data: Record<string, string> = {}) =>
    api.post<{ detail: string }>(`/campaigns/${id}/${action}/`, data, { timeout: 60000 }).then((r) => r.data.detail),
};

export interface CheckinResult {
  result: "ok" | "already" | "cancelled" | "invalid" | "gala_refused"; message: string; gala?: boolean; id?: number; name?: string; organization?: string;
  reference?: string; days?: string[]; today_at?: string; checkins?: { day: string; at: string }[];
}
export interface CheckinPerson {
  id: number; name: string; organization: string; email: string; phone: string; valid: boolean; status: string; category: string; reference: string; badge_sent: boolean; badge_error?: string; checkins: string[];
}
export interface CheckinStats {
  registered: number; today: number; by_day: Record<string, number>; waitlist?: number; capacity?: number | null; unsent?: number;
}

export interface CampaignInput {
  title: string; subject: string; body: string; cta_label: string; cta_url: string; segments: string[]; activities: string[];
  frequency: "once" | "weekly" | "weekend"; weekday: number; send_time: string; start_date: string; end_date: string | null;
}
export interface Campaign extends CampaignInput {
  id: number; status: "draft" | "active" | "paused" | "done"; status_label: string; schedule: string; recipients: number;
  next_send: string | null; stats: { sent: number; failed: number; last_sent_at: string | null }; actions: string[];
}
export interface CountedValue { value: string; count: number }
export interface CampaignOverview {
  contacts: { total: number; active: number; unsubscribed: number; segments: CountedValue[]; activities: CountedValue[] };
  campaigns: Campaign[];
  sending: { problem: string; daily_limit: number; sent_today: number; from: string };
}
export interface CampaignContact { id: number; email: string; organization: string; name: string; segment: string; activity: string; unsubscribed: boolean }
export interface ImportResult {
  created: number; updated: number; unchanged: number; skipped_count: number; unsubscribed_kept: number; columns: string[];
  skipped: { sheet?: string; line: number; value: string; reason: string }[]; sheets?: string[]; ignored_sheets?: string[]; split?: number; duplicates?: number;
}
export interface CampaignPreview { subject: string; html: string; recipients: number; schedule: string }

export interface PrintBadge {
  id: number; number: number; name: string; job_title: string; organization: string; category: string; reference: string;
  token: string; key: string; printed_at: string | null;
}
export interface BadgePrintList {
  total: number; new: number; event: { title: string; dates: string; location: string }; badges: PrintBadge[];
  categories?: { value: string; label: string }[];
}
/** Téléchargement direct (lien) : la session de la Coordination accompagne la requête. */
export const attendanceCsvUrl = () => `${import.meta.env.VITE_API_URL ?? "/api"}/coordination/checkin/presences.csv`;
export const badgesZipUrl = (onlyNew: boolean) => `${import.meta.env.VITE_API_URL ?? "/api"}/coordination/badges/qr.zip${onlyNew ? "?nouveaux=1" : ""}`;
