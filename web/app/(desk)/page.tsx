"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ago, api, message, type Summary, when } from "@/lib/api";
import { useUser } from "@/lib/user";

type Tab = "open" | "approved" | "rejected";
const TABS: [Tab, string][] = [["open", "To review"], ["approved", "Approved"], ["rejected", "Rejected"]];

function State({ doc }: { doc: Summary }) {
  if (doc.status === "queued" || doc.status === "processing") return <span className="muted">Reading…</span>;
  if (doc.status === "failed") return <span className="tag error">Couldn't be read</span>;
  if (doc.status !== "needs_review") return <span className="muted">{doc.decided_at && when(doc.decided_at)}</span>;
  if (doc.check_type) return <span className="tag warning">Check type</span>;
  if (doc.errors) return <span className="tag error">{doc.errors} {doc.errors === 1 ? "error" : "errors"}</span>;
  if (doc.missing) return <span className="tag error">{doc.missing} missing</span>;
  if (doc.to_check) return <span className="tag warning">{doc.to_check} to check</span>;
  return <span className="tag ok">Ready to review</span>;
}

export default function Queue() {
  const user = useUser();
  const [tab, setTab] = useState<Tab>("open");
  const [docs, setDocs] = useState<Summary[] | null>(null);
  const [counts, setCounts] = useState<Record<Tab, number>>();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(0);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const canEdit = user.role !== "viewer";

  const load = useCallback(async () => {
    const r = await api<{ documents: Summary[]; counts: Record<Tab, number> }>(`/documents?status=${tab}`);
    return r;
  }, [tab]);

  useEffect(() => {
    let live = true;
    const refresh = () => load().then((r) => {
      if (!live) return;
      setDocs(r.documents);
      setCounts(r.counts);
    }, (e) => live && setError(message(e)));
    refresh();
    const timer = setInterval(() => document.hidden || refresh(), 4000);
    return () => { live = false; clearInterval(timer); };
  }, [load]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setError("");
    const failures: string[] = [];
    for (const [i, file] of [...files].entries()) {
      setSending(files.length - i);
      const form = new FormData();
      form.append("file", file);
      try {
        await api("/documents", "POST", form);
      } catch (e) {
        failures.push(`${file.name}: ${message(e)}`);
      }
    }
    setSending(0);
    if (input.current) input.current.value = "";
    if (failures.length) setError(failures.join(" "));
    setTab("open");
    load().then((r) => { setDocs(r.documents); setCounts(r.counts); }, () => {});
  }

  return (
    <main className={`page ${over ? "dropping" : ""}`}
      onDragOver={(e) => { if (canEdit) { e.preventDefault(); setOver(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false); }}
      onDrop={(e) => { if (canEdit) { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); } }}>
      <div className="row between">
        <div className="tabs" role="group" aria-label="Filter documents">
          {TABS.map(([key, label]) => (
            <button key={key} aria-pressed={tab === key} onClick={() => { if (tab !== key) { setTab(key); setDocs(null); } }}>
              {label} <span className="count">{counts?.[key] ?? ""}</span>
            </button>
          ))}
        </div>
        {canEdit && (
          <div className="row">
            <span className="muted hide-small">{user.demo ? "Test faxes only, no real patients" : "Drop files anywhere, or"}</span>
            <button className="primary" disabled={sending > 0} onClick={() => input.current?.click()}>
              {sending ? `Uploading ${sending}…` : "Upload documents"}
            </button>
            <input ref={input} type="file" multiple hidden aria-label="Choose documents" accept=".pdf,.tif,.tiff,.png,.jpg,.jpeg"
              onChange={(e) => upload(e.target.files)} />
          </div>
        )}
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      {docs && !docs.length && (
        <p className="empty">{tab === "open" ? "Nothing to review. New documents appear here as they arrive." : `No ${tab} documents yet.`}</p>
      )}
      {!!docs?.length && (
        <table>
          <thead><tr><th>Patient</th><th>Type</th><th>Drug</th><th className="hide-small">File</th><th className="hide-small">Received</th><th>{tab === "open" ? "Status" : "Decided"}</th></tr></thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td><Link href={`/documents/${d.id}`}>{d.patient_name ?? (d.status === "needs_review" ? "No name read" : d.filename)}</Link></td>
                <td>{d.type_label ?? <span className="muted">–</span>}</td>
                <td>{d.drug_name ?? <span className="muted">–</span>}</td>
                <td className="mono hide-small">{d.filename}</td>
                <td className="hide-small" title={when(d.received_at)}>{ago(d.received_at)}</td>
                <td><State doc={d} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
