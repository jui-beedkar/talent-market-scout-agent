import { cn } from "@/lib/utils";

/**
 * Single source of truth for how a saved run is described in the UI, so the
 * Overview dashboard and the History page always agree on what "completed",
 * "no postings", "awaiting answers", "running" and "failed" mean.
 *
 * A run that completed with zero retrieved postings is a valid, honest market
 * finding — it is labelled distinctly (amber) rather than being shown as either
 * a success or a failure.
 */
export type RunStatusCategory =
  | "completed"
  | "no_postings"
  | "awaiting"
  | "running"
  | "failed"
  | "unknown";

export function runStatusCategory(status: string, totalPostings: number): RunStatusCategory {
  if (status === "completed") {
    return totalPostings === 0 ? "no_postings" : "completed";
  }
  switch (status) {
    case "clarifying":
      return "awaiting";
    case "running":
      return "running";
    case "error":
    case "failed":
      return "failed";
    default:
      return "unknown";
  }
}

const CATEGORY_LABEL: Record<RunStatusCategory, string> = {
  completed: "Completed",
  no_postings: "No postings",
  awaiting: "Awaiting answers",
  running: "Running",
  failed: "Failed",
  unknown: "Unknown",
};

const CATEGORY_TONE: Record<RunStatusCategory, string> = {
  completed: "border-joveo-teal/25 bg-joveo-teal-soft text-joveo-teal",
  no_postings: "border-joveo-amber-border bg-joveo-amber-soft text-joveo-amber",
  awaiting: "border-joveo-indigo/25 bg-joveo-indigo-soft text-joveo-indigo",
  running: "border-joveo-indigo/25 bg-joveo-indigo-soft text-joveo-indigo",
  failed: "border-joveo-red/25 bg-joveo-red-soft text-joveo-red",
  unknown: "border-border bg-secondary text-muted-foreground",
};

export function RunStatusPill({
  status,
  totalPostings,
  className,
}: {
  status: string;
  totalPostings: number;
  className?: string;
}) {
  const category = runStatusCategory(status, totalPostings);
  const label =
    category === "unknown" && status
      ? status.charAt(0).toUpperCase() + status.slice(1)
      : CATEGORY_LABEL[category];
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        CATEGORY_TONE[category],
        className,
      )}
    >
      {label}
    </span>
  );
}
