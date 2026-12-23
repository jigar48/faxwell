"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { actionLabel, api, type AuditEvent, type Detail, eventDetail, type Field, message, type Summary, when } from "@/lib/api";
import { useUser } from "@/lib/user";

const ZOOMS = [100, 140, 190];

function PageView({ doc, active }: { doc: Detail; active: Field | undefined }) {
  const [zoom, setZoom] = useState(0);
  const mark = useRef<HTMLDivElement>(null);
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center", inline: "center", behavior: "smooth" });
  }, [active?.name, zoom]);
  return (
    <section className="paper" aria-label="Document pages">
      <div className="row between paper-bar">
        <span className="mono">{doc.filename}</span>
        <button onClick={() => setZoom((zoom + 1) % ZOOMS.length)}>Zoom {ZOOMS[zoom]}%</button>
      </div>
      <div className="paper-scroll">
        {doc.pages.map((p, i) => (
          <div key={i} className="sheet" style={{ width: `${ZOOMS[zoom]}%`, aspectRatio: `${p.width} / ${p.height}` }}>
            {/* eslint-disable-next-line @next/next/no-img-element -- private image, must not go through the optimizer */}
            <img src={`/api/documents/${doc.id}/pages/${i + 1}`} alt={`Page ${i + 1}`} />
            {active?.box && active.page === i + 1 && (
              <div ref={mark} className="mark" style={{
                left: `calc(${active.box[0] * 100}% - 5px)`, top: `calc(${active.box[1] * 100}% - 4px)`,
                width: `calc(${(active.box[2] - active.box[0]) * 100}% + 10px)`, height: `calc(${(active.box[3] - active.box[1]) * 100}% + 8px)`,
              }} />
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

function FieldRow({ field, doc, editable, onFocus, onSave, onConfirm }: {
  field: Field; doc: Detail; editable: boolean; onFocus: () => void;
  onSave: (value: string) => void; onConfirm: () => void;
}) {
  const [text, setText] = useState(field.value ?? "");
  useEffect(() => setText(field.value ?? ""), [field.value]);
  const issues = doc.issues.filter((i) => i.field === field.name);
  const bad = issues.some((i) => i.severity === "error");
  const id = `field-${field.name}`;
  const commit = () => { if (text.trim() !== (field.value ?? "")) onSave(text); };
  const long = field.name === "directions" || field.name === "patient_address";
  const props = {
    id, value: text, readOnly: !editable, onFocus, onBlur: commit, "aria-invalid": bad, "aria-describedby": `${id}-note`,
    onChange: (e: { target: { value: string } }) => setText(e.target.value),
    onKeyDown: (e: React.KeyboardEvent<HTMLElement>) => {
      if (e.key === "Escape") setText(field.value ?? "");
      if (e.key !== "Enter" || e.shiftKey) return;
      e.preventDefault();
      if (text.trim() === (field.value ?? "") && field.needs_check) onConfirm();
      const all = [...document.querySelectorAll<HTMLElement>(".field input, .field textarea")];
      const next = all[all.indexOf(e.currentTarget) + 1] ?? document.getElementById("approve");
      next?.focus();
    },
  };
  return (
    <div className={`field ${bad ? "bad" : field.needs_check ? "check" : ""}`}>
      <label htmlFor={id}>{field.label}{!field.required && <span className="muted"> (optional)</span>}</label>
      {long ? <textarea rows={2} {...props} /> : <input autoComplete="off" {...props} />}
      <div id={`${id}-note`} className="note">
        {issues.map((i) => <p key={i.code}>{i.message}</p>)}
        {field.needs_check && !bad && (
          <p className="row between">
            <span>{field.confidence === "high" ? "Check this value." : "The reader wasn't sure. Compare with the page."}</span>
            {editable && <button className="small" onMouseDown={(e) => e.preventDefault()} onClick={onConfirm}>It's correct</button>}
          </p>
        )}
        {field.extracted_value && field.value !== field.extracted_value && <p className="muted">Originally read as “{field.extracted_value}”</p>}
      </div>
    </div>
  );
}

export default function Review() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const user = useUser();
  const [doc, setDoc] = useState<Detail | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [active, setActive] = useState<string>();
  const [acknowledged, setAcknowledged] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  // Edits run one after another, each using the version the previous one returned.
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const version = useRef(0);

  const show = useCallback((d: Detail) => {
    version.current = d.version;
    setDoc(d);
    api<AuditEvent[]>(`/documents/${d.id}/history`).then(setEvents, () => {});
  }, []);
  const load = useCallback(() => api<Detail>(`/documents/${id}`).then(show), [id, show]);

  useEffect(() => { load().catch((e) => setError(message(e))); }, [load]);
  const waiting = doc?.status === "queued" || doc?.status === "processing";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => load().catch(() => {}), 1500);
    return () => clearInterval(timer);
  }, [waiting, load]);

  function send(path: string, method: string, body: Record<string, unknown> = {}) {
    const run = chain.current.then(async () => {
      try {
        const next = await api<Detail>(`/documents/${id}${path}`, method, method === "PATCH" || body.versioned ? { ...body, versioned: undefined, version: version.current } : undefined);
        setError("");
        show(next);
        return next;
      } catch (e) {
        setError(message(e));
        await load().catch(() => {});
        return null;
      }
    });
    chain.current = run;
    return run;
  }
  const edit = (body: Record<string, unknown>) => send("", "PATCH", body);

  async function decide(path: string, body: Record<string, unknown>) {
    setBusy(true);
    const done = await send(path, "POST", { ...body, versioned: true });
    if (done) {
      const next = await api<{ documents: Summary[] }>("/documents").catch(() => null);
      const target = next?.documents.find((d) => d.status === "needs_review");
      router.push(target ? `/documents/${target.id}` : "/");
    } else setBusy(false);
  }

  if (!doc) return error ? <p className="notice error page">{error}</p> : null;
  const editable = doc.status === "needs_review" && user.role !== "viewer";
  const general = doc.issues.filter((i) => !i.field);
  const errors = doc.issues.filter((i) => i.severity === "error").length;
  const checks = doc.fields.filter((f) => f.needs_check).length;
  const unacknowledged = general.filter((i) => i.severity === "warning" && !acknowledged.includes(i.code)).length;
  const blocker = errors ? `Fix ${errors} ${errors === 1 ? "error" : "errors"} to approve`
    : checks ? `Check ${checks} ${checks === 1 ? "field" : "fields"} to approve`
    : unacknowledged ? "Confirm the warning to approve" : "";

  return (
    <main className="review">
      {doc.pages.length ? <PageView doc={doc} active={doc.fields.find((f) => f.name === active)} />
        : <section className="paper empty">{waiting ? "Preparing pages…" : "No pages to show."}</section>}
      <section className="panel">
        <div className="panel-body">
          <Link href="/" className="back">← All documents</Link>
          {error && <p className="notice error" role="alert">{error}</p>}
          {waiting && <p className="notice" role="status">Reading this document…</p>}
          {doc.status === "approved" && <p className="notice ok">Approved by {doc.decided_by}, {when(doc.decided_at!)}</p>}
          {doc.status === "rejected" && <p className="notice error">Rejected by {doc.decided_by}, {when(doc.decided_at!)}: {doc.reject_reason}</p>}
          {doc.status === "failed" && (
            <div className="notice error">
              <p>{doc.error}</p>
              {user.role !== "viewer" && (
                <p className="row">
                  <button onClick={() => send("/retry", "POST")}>Try again</button>
                  {doc.pages.length > 0 && <button onClick={() => send("/manual", "POST")}>Enter by hand</button>}
                </p>
              )}
            </div>
          )}
          {["needs_review", "approved", "rejected"].includes(doc.status) && (
            <div className="type">
              <label htmlFor="type">Document type</label>
              <select id="type" value={doc.doc_type ?? ""} disabled={!editable} onChange={(e) => edit({ doc_type: e.target.value })}>
                {Object.entries(doc.types).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
              {editable && doc.type_confidence !== "high" && <p className="note">The reader wasn't sure of the type. Check it first.</p>}
            </div>
          )}
          {general.map((i) => (
            <div key={i.code} className={`notice ${i.severity}`}>
              <p>{i.message} {i.code.startsWith("duplicate:") && <Link href={`/documents/${i.code.slice(10)}`} target="_blank">Open it</Link>}</p>
              {editable && i.code === "multiple_items" && <button className="small" onClick={() => edit({ single_item: true })}>There is only one</button>}
              {editable && i.severity === "warning" && (
                <label className="tick">
                  <input type="checkbox" checked={acknowledged.includes(i.code)}
                    onChange={(e) => setAcknowledged(e.target.checked ? [...acknowledged, i.code] : acknowledged.filter((c) => c !== i.code))} />
                  I checked, and this is not a duplicate
                </label>
              )}
            </div>
          ))}
          {editable && !doc.approvable && (
            <p className="notice">This type is handled outside Faxwell. Reject it with a note on where it went, or correct the type above.</p>
          )}
          {doc.fields.map((f) => (
            <FieldRow key={f.name} field={f} doc={doc} editable={editable} onFocus={() => setActive(f.name)}
              onSave={(v) => edit({ values: { [f.name]: v } })} onConfirm={() => edit({ verify: [f.name] })} />
          ))}
          <details>
            <summary>History ({events.length})</summary>
            <ol className="history">
              {events.map((e) => (
                <li key={e.id}><strong>{actionLabel(e.action)}</strong> {eventDetail(e)}<br /><span className="muted">{e.actor}, {when(e.at)}</span></li>
              ))}
            </ol>
          </details>
        </div>
        {editable && (
          <div className="actions">
            {rejecting ? (
              <form className="reject" onSubmit={(e) => { e.preventDefault(); decide("/reject", { reason }); }}>
                <label htmlFor="reason">Why are you rejecting this?</label>
                <input id="reason" autoFocus required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
                <div className="row"><button className="danger" disabled={busy}>Reject document</button>
                  <button type="button" onClick={() => setRejecting(false)}>Cancel</button></div>
              </form>
            ) : (
              <div className="row between">
                <button onClick={() => setRejecting(true)}>Reject…</button>
                {doc.approvable && (
                  <span className="row">
                    <span className="muted" role="status">{blocker}</span>
                    <button id="approve" className="primary" disabled={busy || !!blocker} onClick={() => decide("/approve", { acknowledged })}>Approve</button>
                  </span>
                )}
              </div>
            )}
          </div>
        )}
      </section>
    </main>
  );
}
