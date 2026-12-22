"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SearchForm } from "@/components/SearchForm";
import { SearchTable } from "@/components/SearchTable";
import { api, type SearchSummary } from "@/lib/api";

type Stats = Awaited<ReturnType<typeof api.stats>>;

export default function Home() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [recent, setRecent] = useState<SearchSummary[]>([]);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    const load = () =>
      Promise.all([api.stats(), api.searches("?limit=8")])
        .then(([s, r]) => { setStats(s); setRecent(r.items); setOffline(false); })
        .catch(() => setOffline(true));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const total = stats ? Object.values(stats.searches).reduce((a, b) => a + b, 0) : 0;
  const active = stats
    ? ["PENDING", "PROCESSING", "AWAITING_CAPTCHA", "AWAITING_USER"].reduce((a, k) => a + (stats.searches[k] ?? 0), 0)
    : 0;

  return (
    <>
      <h1>Dashboard</h1>
      <p className="muted">Start a public search on the CERSAI registry and track it until the report is saved.</p>
      {offline && <p className="callout">The backend API isn&apos;t reachable. Check that FastAPI is running and BACKEND_URL is set.</p>}
      <div className="stats">
        <div className="stat"><span className="muted small">Searches</span><b>{total}</b></div>
        <div className="stat"><span className="muted small">Active now</span><b>{active}</b></div>
        <div className="stat"><span className="muted small">Security interests</span><b>{stats?.security_interests ?? 0}</b></div>
        <div className="stat"><span className="muted small">Assets</span><b>{stats?.assets ?? 0}</b></div>
        <div className="stat"><span className="muted small">Reports saved</span><b>{stats?.documents ?? 0}</b></div>
      </div>
      <SearchForm />
      <section className="card">
        <div className="spread"><h2>Recent searches</h2><Link href="/searches">All searches →</Link></div>
        {recent.length === 0 ? <p className="muted">No searches yet.</p> : <SearchTable rows={recent} />}
      </section>
    </>
  );
}
