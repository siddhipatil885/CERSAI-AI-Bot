"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, assetLabel, fmtDay, placeLabel, type SISummary } from "@/lib/api";

export default function Records() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [data, setData] = useState<{ total: number; items: SISummary[] }>({ total: 0, items: [] });

  useEffect(() => {
    const qs = new URLSearchParams({ limit: "100" });
    if (query) qs.set("q", query);
    api.records(`?${qs}`).then(setData).catch(() => setData({ total: 0, items: [] }));
  }, [query]);

  return (
    <>
      <h1>Security interest records</h1>
      <p className="muted">Every security interest the bot has extracted, de-duplicated across searches.</p>
      <section className="card">
        <form className="row" style={{ marginBottom: 12 }} onSubmit={(e) => { e.preventDefault(); setQuery(q); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Creditor, borrower, survey no., asset ID…"
            aria-label="Search records" style={{ flex: "1 1 260px" }} />
          <button className="btn">Filter</button>
          <span className="muted small">{data.total} record(s)</span>
        </form>
        {data.items.length === 0 ? <p className="muted">No records yet. They appear here after a search returns matches.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Secured creditor</th><th>Asset</th><th>Location</th><th>Created</th><th>Charge</th><th>Status</th></tr></thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td><Link href={`/records/${r.id}`}>{r.secured_creditor_name ?? `Record #${r.id}`}</Link>
                      {r.si_id && <div className="muted small">SI ID {r.si_id}</div>}</td>
                    <td className="small">{r.asset ? assetLabel(r.asset) : "—"}</td>
                    <td className="small">{r.asset ? placeLabel(r.asset) : "—"}</td>
                    <td>{fmtDay(r.creation_date)}</td>
                    <td className="small">{r.type_of_charge ?? "—"}</td>
                    <td>{r.status ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
