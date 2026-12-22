"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { api, errorText } from "@/lib/api";
import { CATEGORY_INFO, type Category, fieldsFor } from "@/lib/fields";

export function SearchForm() {
  const router = useRouter();
  const [category, setCategory] = useState<Category>("asset");
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fields = useMemo(() => fieldsFor(category, values), [category, values]);

  const set = (id: string, v: string) => setValues((prev) => ({ ...prev, [id]: v }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    // Only send fields that are currently shown (switching category/type hides stale ones).
    const params = Object.fromEntries(
      fields.map((f) => [f.id, values[f.id]?.trim() ?? ""]).filter(([, v]) => v),
    );
    try {
      const job = await api.create(category, params);
      router.push(`/searches/${job.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2>New CERSAI search</h2>
      <div className="tabs" role="tablist">
        {(Object.keys(CATEGORY_INFO) as Category[]).map((c) => (
          <button key={c} type="button" role="tab" aria-selected={c === category}
            className={`tab ${c === category ? "active" : ""}`}
            onClick={() => { setCategory(c); setValues({}); setError(null); }}>
            {CATEGORY_INFO[c].title}
          </button>
        ))}
      </div>
      <p className="muted small">{CATEGORY_INFO[category].blurb}</p>
      <div className="form">
        {fields.map((f) => (
          <label key={f.id}>
            <span>{f.label}{f.required && <span className="req"> *</span>}</span>
            {f.type === "select" ? (
              <select value={values[f.id] ?? ""} required={f.required} onChange={(e) => set(f.id, e.target.value)}>
                <option value="">Select…</option>
                {f.options!.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : (
              <input type={f.type === "date" ? "date" : "text"} value={values[f.id] ?? ""} required={f.required}
                placeholder={f.hint} onChange={(e) => set(f.id, e.target.value)} />
            )}
          </label>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      <div className="row" style={{ marginTop: 16 }}>
        <button className="btn" disabled={busy}>{busy ? "Queuing…" : "Start search"}</button>
        {category !== "search_report" && (
          <span className="muted small">The portal charges a ₹10 + tax fee per search. You'll be asked to pay in the bot&apos;s browser window.</span>
        )}
      </div>
    </form>
  );
}
