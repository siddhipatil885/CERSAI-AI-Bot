import type { JobStatus } from "@/lib/api";

const STYLE: Record<JobStatus, [string, string]> = {
  PENDING: ["Pending", "info"],
  PROCESSING: ["Processing", "info"],
  AWAITING_CAPTCHA: ["Needs CAPTCHA", "warn"],
  AWAITING_USER: ["Needs your action", "warn"],
  COMPLETED: ["Completed", "ok"],
  FAILED: ["Failed", "err"],
  CANCELLED: ["Cancelled", ""],
};

export function StatusBadge({ status }: { status: JobStatus }) {
  const [label, cls] = STYLE[status] ?? [status, ""];
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function DocStatus({ status }: { status: string }) {
  const cls = status === "DOWNLOADED" ? "ok" : status === "DUPLICATE" ? "info" : "warn";
  return <span className={`badge ${cls}`}>{status.replace("_", " ").toLowerCase()}</span>;
}
