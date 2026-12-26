"use client";

import { useEffect, useState } from "react";
import { type Agent, api, errorText, fmtDate } from "@/lib/api";

const REPO = "https://github.com/siddhipatil885/CERSAI-AI-Bot.git";
const API_URL = process.env.NEXT_PUBLIC_API_URL || "<backend API URL>";

export default function AgentPage() {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () => api.agents().then((a) => { setAgents(a); setError(null); }).catch((e) => setError(errorText(e)));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <h1>Bot agent</h1>
      <p>
        The dashboard and API run online, but the Playwright bot runs on <b>your own PC</b>. CERSAI refuses headless
        server browsers (HTTP 403), and you need to see the bot&apos;s browser to type the CAPTCHA (or use the
        dashboard) and to pay the portal&apos;s ₹10 + GST fee. The agent connects to the same database as this
        dashboard, so everything it captures shows up here.
      </p>

      <section className="card">
        <h2>Agents</h2>
        {error && <p className="error">{error}</p>}
        {agents === null ? <p className="muted">Loading…</p> : agents.length === 0 ? (
          <p className="muted">No agent has connected yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Machine</th><th>Status</th><th>Last seen</th></tr></thead>
              <tbody>
                {agents.map((a) => (
                  <tr key={a.id}>
                    <td>{a.name}</td>
                    <td className="small">{a.hostname}</td>
                    <td>{a.online ? (a.busy_with ? "online · running a search" : "online · idle") : <span className="muted">offline</span>}</td>
                    <td className="small">{fmtDate(a.last_seen_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Start the agent (Windows)</h2>
        <p className="small muted">Needs Python 3.11+ (python.org, tick &quot;Add to PATH&quot;), Git, and Microsoft Edge or
          Google Chrome. You get the agent token from the project owner.</p>
        <pre>{`git clone ${REPO}
cd CERSAI-AI-Bot
powershell -ExecutionPolicy Bypass -File agent\\setup.ps1 -Server ${API_URL} -Token <agent-token>
powershell -ExecutionPolicy Bypass -File agent\\start.ps1`}</pre>
        <h2>macOS / Linux</h2>
        <pre>{`git clone ${REPO}
cd CERSAI-AI-Bot
./agent/setup.sh ${API_URL} <agent-token>
./agent/start.sh`}</pre>
        <p className="small">Keep the agent window open. When the agent shows as <b>online</b> above, start a search from
          the dashboard: a browser window opens on your PC, the bot fills in the form, you enter the CAPTCHA (here or in
          that window), tick the declaration and pay there, and the bot collects the results and the report.</p>
      </section>
    </>
  );
}
