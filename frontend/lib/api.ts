// Typed client for the FastAPI backend, reached through the /api proxy route.

export type JobStatus =
  | "PENDING" | "PROCESSING" | "AWAITING_CAPTCHA" | "AWAITING_USER" | "COMPLETED" | "FAILED" | "CANCELLED";

export const ACTIVE: JobStatus[] = ["PENDING", "PROCESSING", "AWAITING_CAPTCHA", "AWAITING_USER"];

export type Asset = {
  id: number;
  portal_asset_id: string | null;
  asset_category: string | null;
  asset_type: string | null;
  asset_sub_type: string | null;
  description: string | null;
  survey_number: string | null;
  plot_number: string | null;
  house_flat_number: string | null;
  floor_number: string | null;
  building: string | null;
  project_society: string | null;
  street: string | null;
  pocket: string | null;
  locality: string | null;
  area: string | null;
  address: string | null;
  city: string | null;
  district: string | null;
  state: string | null;
  pincode: string | null;
  identifiers: Record<string, string>;
  first_seen_at: string;
  last_seen_at: string;
};

export type SISummary = {
  id: number;
  si_id: string | null;
  registration_type: string | null;
  status: string | null;
  creation_date: string | null;
  financing_type: string | null;
  type_of_charge: string | null;
  secured_creditor_name: string | null;
  asset: Asset | null;
};

export type Doc = {
  id: number;
  search_request_id: string | null;
  kind: string;
  status: string;
  search_reference_number: string | null;
  filename: string | null;
  size_bytes: number | null;
  note: string | null;
  created_at: string;
};

export type SearchSummary = {
  id: string;
  category: "asset" | "debtor" | "search_report";
  params: Record<string, string>;
  status: JobStatus;
  status_message: string | null;
  awaiting_reason: string | null;
  search_reference_number: string | null;
  transaction_id: string | null;
  fee_amount: string | null;
  total_reported: number | null;
  result_count: number;
  attempts: number;
  agent_id: string | null;
  report_asset_id: string | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type SearchDetail = SearchSummary & {
  captcha_attempts: number;
  has_captcha: boolean;
  has_screenshot: boolean;
  logs: { id: number; level: string; step: string | null; message: string; screenshot_path: string | null; created_at: string }[];
  results: { id: number; page_number: number; position: number; asset: Asset; security_interest: SISummary | null }[];
  documents: Doc[];
};

export type Record_ = SISummary & {
  registration_timestamp: string | null;
  total_secured_amount: string | null;
  satisfaction_date: string | null;
  satisfaction_reason: string | null;
  creditor_office_name: string | null;
  creditor_address: Record<string, string> | null;
  attachment_order: Record<string, string> | null;
  parties: { role: string; party_type: string | null; name: string; is_asset_owner: boolean | null }[];
  transactions: {
    portal_transaction_id: string;
    event_kind: string;
    transaction_type: string | null;
    transaction_sub_type: string | null;
    process_name: string | null;
    created_by: string | null;
    created_at_portal: string | null;
  }[];
  documents: Doc[];
  searches: SearchSummary[];
};

export type Page<T> = { total: number; items: T[] };

export type Agent = {
  id: string;
  name: string;
  hostname: string | null;
  browser: string | null;
  busy_with: string | null;
  first_seen_at: string;
  last_seen_at: string;
  online: boolean;
};

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? res.statusText);
  return body as T;
}

export const api = {
  stats: () => call<{ searches: Record<string, number>; assets: number; security_interests: number; documents: number }>("/stats"),
  searches: (qs = "") => call<Page<SearchSummary>>(`/searches${qs}`),
  search: (id: string) => call<SearchDetail>(`/searches/${id}`),
  create: (category: string, params: Record<string, string>, agent_id: string | null) =>
    call<SearchDetail>("/searches", { method: "POST", body: JSON.stringify({ category, params, agent_id }) }),
  reportAsset: (id: string, asset_id: string) =>
    call<SearchDetail>(`/searches/${id}/report-asset`, { method: "POST", body: JSON.stringify({ asset_id }) }),
  agents: () => call<Agent[]>("/agents"),
  captcha: (id: string, answer: string) =>
    call<SearchDetail>(`/searches/${id}/captcha`, { method: "POST", body: JSON.stringify({ answer }) }),
  action: (id: string, action: "continue" | "cancel" | "retry" | "reprocess") =>
    call<SearchDetail>(`/searches/${id}/${action}`, { method: "POST" }),
  records: (qs = "") => call<Page<SISummary>>(`/records${qs}`),
  record: (id: string) => call<Record_>(`/records/${id}`),
  assets: (qs = "") => call<Page<Asset>>(`/assets${qs}`),
  documents: () => call<Page<Doc>>("/documents"),
};

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail as { errors?: string[]; message?: string } | string;
    if (typeof d === "string") return d;
    if (d?.errors) return d.errors.join("; ");
    if (d?.message) return d.message;
  }
  return e instanceof Error ? e.message : String(e);
}

export const fmtDate = (s: string | null | undefined) =>
  s ? new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";

export const fmtDay = (s: string | null | undefined) =>
  s ? new Date(s).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "—";

export function assetLabel(a: Asset): string {
  const parts = [
    a.survey_number && `Survey ${a.survey_number}`,
    a.plot_number && `Plot ${a.plot_number}`,
    a.house_flat_number && `Flat ${a.house_flat_number}`,
    a.building, a.locality,
    ...Object.values(a.identifiers ?? {}),
    a.description,
  ].filter(Boolean);
  return parts.join(", ") || `Asset ${a.portal_asset_id ?? a.id}`;
}

export function placeLabel(a: Asset): string {
  return [a.city, a.district, a.state, a.pincode].filter(Boolean).join(", ") || "—";
}
