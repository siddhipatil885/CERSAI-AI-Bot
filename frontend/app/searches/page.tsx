"use client";

import { useEffect, useState } from "react";
import { SearchTable } from "@/components/SearchTable";
import { api, type SearchSummary } from "@/lib/api";

const STATUSES = ["", "PENDING", "PROCESSING", "AWAITING_CAPTCHA", "AWAITING_USER", "COMPLETED", "FAILED", "CANCELLED"];
const PAGE = 25;

export default function SearchHistory() {
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ total: number; items: SearchSummary[] }>({ total: 0, items: [] });

  useEffect(() => {
    const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (status) qs.set("status", status);
    if (category) qs.set("category", category);
    api.searches(`?${qs}`).then(setData).catch(() => setData({ total: 0, items: [] }));
  }, [status, category, offset]);

  return (
    <>
      <h1>Search history</h1>
      <p className="muted">Every search request with its status, portal reference and results.</p>
      <section className="card">
        <div className="row" style={{ marginBottom: 12 }}>
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} aria-label="Status">
            {STATUSES.map((s) => <option key={s} value={s}>{s || "All statuses"}</option>)}
          </select>
          <select value={category} onChange={(e) => { setCategory(e.target.value); setOffset(0); }} aria-label="Type">
            <option value="">All types</option><option value="asset">Asset</option>
            <option value="debtor">Debtor</option><option value="search_report">Search report</option>
          </select>
          <span className="muted small">{data.total} search(es)</span>
        </div>
        {data.items.length ? <SearchTable rows={data.items} /> : <p className="muted">Nothing here.</p>}
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</button>
          <button className="btn secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
        </div>
      </section>
    </>
  );
}
