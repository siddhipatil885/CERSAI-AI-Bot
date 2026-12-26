"use client";

import Link from "next/link";
import { Fragment, use, useEffect, useState } from "react";
import { DocStatus, StatusBadge } from "@/components/StatusBadge";
import { api, assetLabel, errorText, fmtDate, fmtDay, type Record_ } from "@/lib/api";

const ROLE: Record<string, string> = {
  BORROWER: "Borrower / debtor", ASSESSEE: "Assessee", SECURED_CREDITOR: "Secured creditor", ASSET_OWNER: "Asset owner",
};

export default function RecordPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [r, setR] = useState<Record_ | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.record(id).then(setR).catch((e) => setError(errorText(e))); }, [id]);
  if (!r) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  const a = r.asset;
  const addr = r.creditor_address;

  return (
    <>
      <p className="small"><Link href="/records">← All records</Link></p>
      <h1>{r.secured_creditor_name ?? `Record #${r.id}`}</h1>
      <p className="muted">{[r.registration_type?.replace("_", " ").toLowerCase(), r.status, r.si_id && `SI ID ${r.si_id}`].filter(Boolean).join(" · ")}</p>

      <div className="grid grid-2">
        <section className="card">
          <h2>Security interest</h2>
          <dl className="kv">
            <dt>Creation date</dt><dd>{fmtDay(r.creation_date)}</dd>
            <dt>Registered on portal</dt><dd>{fmtDate(r.registration_timestamp)}</dd>
            <dt>Type of finance</dt><dd>{r.financing_type ?? "—"}</dd>
            <dt>Type of charge</dt><dd>{r.type_of_charge ?? "—"}</dd>
            {r.total_secured_amount && <><dt>Total secured amount</dt><dd>₹{Number(r.total_secured_amount).toLocaleString("en-IN")}</dd></>}
            <dt>Status</dt><dd>{r.status ?? "—"}</dd>
            {r.status === "SATISFIED" && <><dt>Satisfied on</dt><dd>{fmtDay(r.satisfaction_date)}{r.satisfaction_reason ? ` · ${r.satisfaction_reason}` : ""}</dd></>}
            {r.attachment_order && <><dt>Attachment order</dt><dd>{Object.values(r.attachment_order).filter(Boolean).join(" · ")}</dd></>}
          </dl>
          <h3>Secured creditor</h3>
          <dl className="kv">
            <dt>Institution</dt><dd>{r.secured_creditor_name ?? "—"}</dd>
            <dt>Office</dt><dd>{r.creditor_office_name ?? "—"}</dd>
            {addr && <><dt>Address</dt><dd>{[addr.addressLine1, addr.addressLine2, addr.addressLine3, addr.cityTownVillage, addr.district, addr.stateName, addr.pincode].filter(Boolean).join(", ")}</dd></>}
          </dl>
        </section>
        <section className="card">
          <h2>Asset</h2>
          {a ? (
            <dl className="kv">
              <dt>Asset ID</dt><dd>{a.portal_asset_id ?? "—"}</dd>
              <dt>Category</dt><dd>{[a.asset_category, a.asset_type, a.asset_sub_type].filter(Boolean).join(" › ")}</dd>
              <dt>Description</dt><dd>{assetLabel(a)}</dd>
              {a.survey_number && <><dt>Survey / CTS no.</dt><dd>{a.survey_number}</dd></>}
              {a.floor_number && <><dt>Floor</dt><dd>{a.floor_number}</dd></>}
              {a.area && <><dt>Area</dt><dd>{a.area}</dd></>}
              {a.address && <><dt>Address</dt><dd>{a.address}</dd></>}
              <dt>City / District</dt><dd>{[a.city, a.district].filter(Boolean).join(", ") || "—"}</dd>
              <dt>State / PIN</dt><dd>{[a.state, a.pincode].filter(Boolean).join(" ") || "—"}</dd>
              {Object.entries(a.identifiers).map(([k, v]) => <Fragment key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{v}</dd></Fragment>)}
            </dl>
          ) : <p className="muted">No asset details captured.</p>}
          <h3>Parties</h3>
          <ul>
            {r.parties.map((p) => (
              <li key={`${p.role}-${p.name}`}>{p.name} <span className="muted small">({ROLE[p.role] ?? p.role}{p.party_type ? `, ${p.party_type}` : ""}{p.is_asset_owner ? ", asset owner" : ""})</span></li>
            ))}
          </ul>
        </section>
      </div>

      <section className="card">
        <h2>Transaction history</h2>
        {r.transactions.length === 0 ? <p className="muted">The portal didn&apos;t return a transaction history for this record.</p> : (
          <ul className="timeline">
            {r.transactions.map((t) => (
              <li key={t.portal_transaction_id}>
                <b>{t.event_kind.toLowerCase()}</b> · {fmtDate(t.created_at_portal)}
                <div className="small muted">{[t.transaction_type, t.transaction_sub_type, t.process_name, `Txn ${t.portal_transaction_id}`].filter(Boolean).join(" · ")}</div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <h2>Found in searches</h2>
        <ul>
          {r.searches.map((s) => (
            <li key={s.id}><Link href={`/searches/${s.id}`}>{fmtDate(s.created_at)}</Link> <StatusBadge status={s.status} /> <span className="muted small">{s.search_reference_number}</span></li>
          ))}
        </ul>
        {r.documents.length > 0 && <>
          <h3>Documents</h3>
          <ul>{r.documents.map((d) => <li key={d.id}>{d.filename ? <a href={`/api/documents/${d.id}/download`}>{d.filename}</a> : d.kind} <DocStatus status={d.status} /></li>)}</ul>
        </>}
      </section>
    </>
  );
}
