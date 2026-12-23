"use client";
import { useEffect, useState } from "react";
import { api, message } from "@/lib/api";

type Insights = {
  days: number; approved: number; median_review_seconds: number | null; field_accuracy: number | null; runs: number;
  cost_usd: number; median_latency_ms: number | null; failed_deliveries: number;
  fields: { label: string; total: number; right: number; accuracy: number }[];
};
const pct = (n: number) => `${(n * 100).toFixed(n === 1 ? 0 : 1)}%`;
const duration = (s: number) => (s < 90 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);

export default function InsightsPage() {
  const [data, setData] = useState<Insights>();
  const [error, setError] = useState("");
  useEffect(() => { api<Insights>("/insights").then(setData, (e) => setError(message(e))); }, []);
  if (!data) return error ? <p className="notice error page">{error}</p> : null;
  const figures: [string, string][] = [
    ["Approved", String(data.approved)],
    ["Fields read correctly", data.field_accuracy === null ? "–" : pct(data.field_accuracy)],
    ["Median review time", data.median_review_seconds === null ? "–" : duration(data.median_review_seconds)],
    ["Median reading time", data.median_latency_ms === null ? "–" : `${(data.median_latency_ms / 1000).toFixed(1)} s`],
    ["Estimated AI cost", `$${data.cost_usd.toFixed(2)}`],
  ];
  return (
    <main className="page">
      <h1>Last {data.days} days</h1>
      {data.failed_deliveries > 0 && <p className="notice error">{data.failed_deliveries} approved records could not be delivered to your webhook. They are still available from the records API.</p>}
      <dl className="figures">{figures.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <h2>Accuracy by field</h2>
      <p className="muted">How often the approved value matched what was first read. Lowest first.</p>
      {data.fields.length ? (
        <table className="bars">
          <thead><tr><th>Field</th><th>Read correctly</th><th>Documents</th></tr></thead>
          <tbody>{data.fields.map((f) => (
            <tr key={f.label}><td>{f.label}</td>
              <td><span className="bar"><span style={{ width: `${f.accuracy * 100}%` }} /></span> {pct(f.accuracy)}</td>
              <td>{f.right} of {f.total}</td></tr>
          ))}</tbody>
        </table>
      ) : <p className="empty">Approve a document to see accuracy here.</p>}
    </main>
  );
}
