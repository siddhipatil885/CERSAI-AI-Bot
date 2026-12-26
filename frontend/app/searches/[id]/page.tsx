"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { DocStatus, StatusBadge } from "@/components/StatusBadge";
import { labelFor } from "@/lib/fields";
import { ACTIVE, type Agent, api, assetLabel, errorText, fmtDate, fmtDay, placeLabel, type SearchDetail } from "@/lib/api";

export default function SearchPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [job, setJob] = useState<SearchDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const load = useCallback(() => {
    api.search(id).then((j) => { setJob(j); setError(null); }).catch((e) => setError(errorText(e)));
    setTick((t) => t + 1);
  }, [id]);

  useEffect(() => {
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [load]);

  if (!job) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  const active = ACTIVE.includes(job.status);

  async function act(action: "continue" | "cancel" | "retry" | "reprocess") {
    try { setJob(await api.action(id, action)); } catch (e) { setError(errorText(e)); }
  }

  return (
    <>
      <div className="spread">
        <div>
          <h1>{job.category === "search_report" ? "Search report" : `${job.category[0].toUpperCase()}${job.category.slice(1)} search`}</h1>
          <p className="muted small">Started {fmtDate(job.created_at)} · attempt {job.attempts}</p>
        </div>
        <div className="row">
          <StatusBadge status={job.status} />
          {active && <button className="btn danger" onClick={() => act("cancel")}>Cancel</button>}
          {(job.status === "FAILED" || job.status === "CANCELLED") && (
            <button className="btn secondary" onClick={() => act("retry")}>Retry</button>
          )}
          {!active && job.result_count > 0 && (
            <button className="btn secondary" title="Re-run extraction on the stored portal responses (no new search or fee)"
              onClick={() => act("reprocess")}>Re-process data</button>
          )}
        </div>
      </div>

      {error && <p className="error">{error}</p>}
      <div className={`callout ${job.status === "FAILED" ? "" : "info"}`} style={{ marginBottom: 16 }}>
        {job.status_message ?? "—"}
        {job.error && job.error !== job.status_message && <div className="error small">{job.error}</div>}
      </div>

      {job.status === "AWAITING_CAPTCHA" && <CaptchaPanel job={job} onDone={setJob} />}
      {job.status === "AWAITING_USER" && job.awaiting_reason === "report_choice" && (
        <ReportChoice job={job} onDone={setJob} />
      )}
      {job.status === "PENDING" && <PendingHint agentId={job.agent_id} />}
      {job.status === "AWAITING_USER" && job.awaiting_reason !== "report_choice" && (
        <section className="card">
          <h2>Your turn: complete this step in the bot&apos;s browser window</h2>
          <p>{job.status_message}</p>
          <p className="muted small">
            The bot never ticks the declaration or makes payments. It picks up the results automatically when they load.
            Click the button below only if you&apos;ve finished and the bot hasn&apos;t moved on.
          </p>
          <button className="btn" onClick={() => act("continue")}>I&apos;ve done it</button>
        </section>
      )}

      <div className="grid grid-2">
        <section className="card">
          <h2>Search</h2>
          <dl className="kv">
            {Object.entries(job.params).map(([k, v]) => <KV key={k} k={labelFor(k)} v={v} />)}
            <KV k="Search reference no." v={job.search_reference_number} />
            <KV k="Transaction ID" v={job.transaction_id} />
            <KV k="Fee" v={job.fee_amount && `₹${job.fee_amount}`} />
            <KV k="Finished" v={job.finished_at && fmtDate(job.finished_at)} />
          </dl>
        </section>
        {job.has_screenshot && active && (
          <section className="card">
            <h2>Bot browser (live)</h2>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="live" alt="Current view of the bot's browser" src={`/api/searches/${id}/screenshot.png?t=${Math.floor(tick / 2)}`} />
          </section>
        )}
      </div>

      <section className="card">
        <h2>Matching records ({job.result_count}{job.total_reported != null ? ` of ${job.total_reported} reported` : ""})</h2>
        {job.results.length === 0 ? (
          <p className="muted">{job.status === "COMPLETED" ? "The portal found no matching records." : "No results yet."}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>#</th><th>Asset</th><th>Location</th><th>Secured creditor</th><th>Created</th><th>Status</th><th></th></tr></thead>
              <tbody>
                {job.results.map((r, i) => (
                  <tr key={r.id}>
                    <td>{i + 1}</td>
                    <td><div>{assetLabel(r.asset)}</div><div className="muted small">{[r.asset.asset_category, r.asset.asset_type, r.asset.portal_asset_id && `ID ${r.asset.portal_asset_id}`].filter(Boolean).join(" · ")}</div></td>
                    <td className="small">{placeLabel(r.asset)}</td>
                    <td>{r.security_interest?.secured_creditor_name ?? <span className="muted">details not opened</span>}</td>
                    <td>{fmtDay(r.security_interest?.creation_date)}</td>
                    <td>{r.security_interest?.status ?? "—"}</td>
                    <td>{r.security_interest && <Link href={`/records/${r.security_interest.id}`}>Details →</Link>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Reports & documents</h2>
        {job.documents.length === 0 ? <p className="muted">None yet.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>File</th><th>Type</th><th>Status</th><th>Size</th><th>Note</th></tr></thead>
              <tbody>
                {job.documents.map((d) => (
                  <tr key={d.id}>
                    <td>{d.filename && d.status !== "RESTRICTED" && d.status !== "PAYMENT_REQUIRED"
                      ? <a href={`/api/documents/${d.id}/download`}>{d.filename}</a> : "—"}</td>
                    <td>{d.kind.replaceAll("_", " ").toLowerCase()}</td>
                    <td><DocStatus status={d.status} /></td>
                    <td>{d.size_bytes ? `${Math.round(d.size_bytes / 1024)} KB` : "—"}</td>
                    <td className="small">{d.note ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Automation log</h2>
        <div className="logs">
          {[...job.logs].reverse().map((l) => (
            <div key={l.id} className={l.level === "ERROR" ? "error" : l.level === "WARN" ? "" : "muted"}>
              {new Date(l.created_at).toLocaleTimeString("en-IN")} [{l.step ?? "-"}] {l.message}
            </div>
          ))}
        </div>
      </section>
    </>
  );
}

function KV({ k, v }: { k: string; v: string | null | undefined | false }) {
  if (!v) return null;
  return <><dt>{k}</dt><dd>{v}</dd></>;
}

function CaptchaPanel({ job, onDone }: { job: SearchDetail; onDone: (j: SearchDetail) => void }) {
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const attempt = job.captcha_attempts;

  useEffect(() => { setAnswer(""); setBusy(false); }, [attempt]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try { onDone(await api.captcha(job.id, answer)); } catch (e2) { setErr(errorText(e2)); setBusy(false); }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2>Enter the CAPTCHA</h2>
      <p className="muted small">This is the portal&apos;s own CAPTCHA, taken from the bot&apos;s browser. It&apos;s case-sensitive. (Typing it in the bot&apos;s own browser window and clicking Submit there works too.)
        {attempt > 1 && " The last answer was rejected, so the portal showed a new image."}</p>
      <div className="row">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className="captcha-img" alt="CAPTCHA image from the CERSAI portal" src={`/api/searches/${job.id}/captcha.png?a=${attempt}`} />
        <input autoFocus value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Type the characters"
          aria-label="CAPTCHA answer" autoComplete="off" spellCheck={false} />
        <button className="btn" disabled={!answer || busy}>{busy ? "Sending…" : "Submit"}</button>
      </div>
      {err && <p className="error">{err}</p>}
    </form>
  );
}

function ReportChoice({ job, onDone }: { job: SearchDetail; onDone: (j: SearchDetail) => void }) {
  const [err, setErr] = useState<string | null>(null);
  async function pick(assetId: string) {
    try { onDone(await api.reportAsset(job.id, assetId)); } catch (e) { setErr(errorText(e)); }
  }
  return (
    <section className="card">
      <h2>Choose the asset for the search report</h2>
      <p>{job.status_message}</p>
      <p className="muted small">CERSAI allows one report download per search, for one asset. All records below are
        already saved; this only decides which official PDF report the bot downloads.</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Asset</th><th>Location</th><th>Secured creditor</th><th></th></tr></thead>
          <tbody>
            {job.results.filter((r) => r.asset.portal_asset_id).map((r) => (
              <tr key={r.id}>
                <td>{assetLabel(r.asset)}<div className="muted small">ID {r.asset.portal_asset_id}</div></td>
                <td className="small">{placeLabel(r.asset)}</td>
                <td>{r.security_interest?.secured_creditor_name ?? "—"}</td>
                <td><button className="btn" onClick={() => pick(r.asset.portal_asset_id!)}>Download this report</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {err && <p className="error">{err}</p>}
    </section>
  );
}

function PendingHint({ agentId }: { agentId: string | null }) {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  useEffect(() => { api.agents().then(setAgents).catch(() => setAgents([])); }, []);
  if (agents === null) return null;
  const online = agents.filter((a) => a.online && (!agentId || a.id === agentId));
  if (online.length) return null;
  return (
    <p className="callout" style={{ marginBottom: 16 }}>
      Waiting for a bot agent. {agentId ? "The selected agent is offline." : "No bot agent is online."}{" "}
      <Link href="/agent">Start the bot agent on your PC</Link>; it will pick this search up automatically.
    </p>
  );
}
