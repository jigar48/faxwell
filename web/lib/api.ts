export type User = { email: string; name: string; role: "admin" | "reviewer" | "viewer"; demo: boolean; extractor: string };
export type Status = "queued" | "processing" | "needs_review" | "approved" | "rejected" | "failed";
export type Summary = {
  id: string; filename: string; source: string; status: Status; doc_type: string | null; type_label: string | null;
  received_at: string; decided_at: string | null; decided_by: string | null;
  patient_name: string | null; drug_name: string | null; to_check: number; missing: number; errors: number; check_type: boolean;
};
export type Field = {
  name: string; label: string; required: boolean; value: string | null; extracted_value: string | null;
  confidence: "high" | "medium" | "low"; page: number | null; box: [number, number, number, number] | null;
  verified: boolean; needs_check: boolean;
};
export type Issue = { code: string; severity: "error" | "warning"; message: string; field: string | null };
export type Detail = Summary & {
  version: number; type_confidence: string | null; multiple_items: boolean; pages: { width: number; height: number }[];
  error: string | null; reject_reason: string | null; types: Record<string, string>; approvable: boolean;
  issues: Issue[]; fields: Field[];
};
export type AuditEvent = {
  id: number; at: string; actor: string; action: string; document_id: string | null; detail: Record<string, unknown>;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { "x-requested-with": "faxwell", ...(body && !form ? { "content-type": "application/json" } : {}) },
      body: form ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  if (res.ok) return res.json();
  if (res.status === 401 && path !== "/login") window.location.assign("/login");
  const detail = await res.json().then((j) => j.detail).catch(() => null);
  throw new ApiError(res.status, typeof detail === "string" ? detail : "Something went wrong. Try again.");
}

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

export const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export function ago(iso: string) {
  const min = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  return min < 1 ? "just now" : min < 60 ? `${min} min` : min < 1440 ? `${Math.floor(min / 60)} h` : `${Math.floor(min / 1440)} d`;
}

const ACTIONS: Record<string, string> = {
  "document.received": "Received", "document.extracted": "Fields read", "document.viewed": "Viewed",
  "document.retyped": "Changed type", "document.confirmed_single": "Confirmed one prescription",
  "document.approved": "Approved", "document.rejected": "Rejected", "document.failed": "Reading failed",
  "document.retried": "Retried", "document.manual_entry": "Switched to manual entry",
  "field.changed": "Changed field", "field.confirmed": "Confirmed field", "record.delivered": "Record delivered",
  "record.delivery_failed": "Record delivery failed", "records.read": "Records read by API", login: "Signed in",
  "login.failed": "Failed sign-in", "user.created": "User created",
};
export const actionLabel = (a: string) => ACTIONS[a] ?? a;

export function eventDetail(e: AuditEvent) {
  const d = e.detail as Record<string, string | null>;
  if (e.action === "field.changed") return `${d.field}: ${d.before ?? "empty"} → ${d.after ?? "empty"}`;
  if (e.action === "field.confirmed") return String(d.field);
  if (e.action === "document.retyped") return `${d.before ?? "none"} → ${d.after}`;
  if (e.action === "document.rejected" || e.action === "document.failed") return String(d.reason);
  if (e.action === "document.received") return String(d.filename);
  if (e.action === "document.extracted") return d.model ?? `${d.extractor} (no AI)`;
  return "";
}
