import Link from "next/link";
import { StatusBadge } from "@/components/StatusBadge";
import { fmtDate, type SearchSummary } from "@/lib/api";

export function SearchTable({ rows }: { rows: SearchSummary[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Started</th><th>Type</th><th>Search details</th><th>Status</th><th>Results</th><th>Search ref.</th></tr></thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id}>
              <td><Link href={`/searches/${s.id}`}>{fmtDate(s.created_at)}</Link></td>
              <td>{s.category.replace("_", " ")}</td>
              <td className="small">{Object.values(s.params).slice(0, 4).join(" · ")}</td>
              <td><StatusBadge status={s.status} /></td>
              <td>{s.result_count}{s.total_reported != null && s.total_reported !== s.result_count ? ` / ${s.total_reported}` : ""}</td>
              <td className="small">{s.search_reference_number ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
