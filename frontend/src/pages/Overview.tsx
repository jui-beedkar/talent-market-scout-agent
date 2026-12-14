"use client";

import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Info, Plus, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { RunStatusPill } from "@/components/dashboard/RunStatusPill";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { DashboardMetrics } from "@/lib/types";
import type { RunSummary } from "@/lib/api";

const EMPTY_METRICS: DashboardMetrics = {
  total_runs: 0,
  completed_analyses: 0,
  total_postings: 0,
  markets_analyzed: 0,
  zero_posting_runs: 0,
  failed_runs: 0,
  latest_analysis_date: null,
};

function formatDate(iso: string | null) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return iso.slice(0, 10);
  }
}

export default function Overview() {
  const navigate = useNavigate();
  const [metrics, setMetrics] = useState<DashboardMetrics>(EMPTY_METRICS);
  const [recent, setRecent] = useState<RunSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getDashboardMetrics(), api.listAnalyses()])
      .then(([m, runs]) => {
        if (cancelled) return;
        setMetrics(m);
        setRecent(runs.slice(0, 6));
        setLoading(false);
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message || "Failed to load dashboard data.");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="flex h-96 flex-col items-center justify-center">
        <div className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-joveo-indigo border-t-transparent" />
        <p className="text-sm text-muted-foreground">Loading dashboard…</p>
      </div>
    );
  }

  const stats = [
    { label: "Completed analyses", value: metrics.completed_analyses, hint: "with retrieved postings" },
    { label: "Job postings retrieved", value: metrics.total_postings, hint: "across completed analyses" },
    { label: "Markets analysed", value: metrics.markets_analyzed, hint: "distinct role + location" },
    { label: "Latest analysis", value: formatDate(metrics.latest_analysis_date), hint: "most recent run" },
  ];

  const hasNotice = metrics.zero_posting_runs > 0 || metrics.failed_runs > 0;

  return (
    <div className="space-y-8">
      {/* Welcome */}
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-joveo-navy sm:text-3xl">
            Welcome to Talent Market Scout
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-muted-foreground">
            Understand how competitive a role is, what it pays, and which skills to lead with —
            backed by real job postings.
          </p>
        </div>
        <Button
          size="lg"
          onClick={() => navigate("/new-analysis")}
          className="shrink-0 bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
        >
          <Plus className="h-4 w-4" /> New analysis
        </Button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-joveo-amber-border bg-joveo-amber-soft px-4 py-3 text-sm text-joveo-amber">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Metrics */}
      <div className="grid grid-cols-2 divide-border overflow-hidden rounded-xl border border-border bg-card sm:grid-cols-4 sm:divide-x">
        {stats.map((s, i) => (
          <div
            key={s.label}
            className={cn(
              "p-5",
              i < 2 && "border-b border-border sm:border-b-0",
              i % 2 === 1 && "border-l border-border sm:border-l-0",
            )}
          >
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {s.label}
            </p>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-joveo-navy">{s.value}</p>
            <p className="mt-1 text-xs text-muted-foreground">{s.hint}</p>
          </div>
        ))}
      </div>

      {/* Coverage / limitations notice */}
      {hasNotice && (
        <div className="flex items-start gap-3 rounded-xl border border-joveo-amber-border bg-joveo-amber-soft px-4 py-3.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-joveo-amber" />
          <div className="text-sm text-joveo-amber">
            <p className="font-medium">Coverage note</p>
            <p className="mt-0.5 leading-relaxed">
              {metrics.zero_posting_runs > 0 && (
                <>
                  {metrics.zero_posting_runs} completed run(s) returned no postings from the
                  configured provider — these produced a report explaining the limitation and are
                  excluded from headline metrics.
                </>
              )}
              {metrics.zero_posting_runs > 0 && metrics.failed_runs > 0 && " "}
              {metrics.failed_runs > 0 && (
                <>{metrics.failed_runs} run(s) did not complete successfully.</>
              )}
            </p>
          </div>
        </div>
      )}

      {/* Recent analyses */}
      <div>
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold tracking-tight text-joveo-navy">
              Recent analyses
            </h2>
            <p className="mt-0.5 text-sm text-muted-foreground">Newest first.</p>
          </div>
          <Link
            to="/history"
            className="text-sm font-medium text-joveo-indigo hover:underline"
          >
            View all
          </Link>
        </div>

        <Card className="overflow-hidden">
          <CardContent className="p-0">
            {recent.length === 0 ? (
              <div className="py-14 text-center">
                <p className="text-sm font-medium text-joveo-navy">No analyses yet</p>
                <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
                  Run your first market analysis to see hiring demand, salary bands, in-demand
                  skills, and a hiring outlook.
                </p>
                <Button
                  className="mt-5 bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
                  onClick={() => navigate("/new-analysis")}
                >
                  Create your first analysis
                </Button>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Role &amp; location</TableHead>
                    <TableHead className="w-28 text-center">Date</TableHead>
                    <TableHead className="w-24 text-center">Postings</TableHead>
                    <TableHead className="w-36 text-center">Status</TableHead>
                    <TableHead className="w-28 text-right">Report</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {recent.map((run) => (
                    <TableRow key={run.run_id}>
                      <TableCell className="font-medium text-joveo-navy">
                        {run.role || "—"}
                        <span className="font-normal text-muted-foreground">
                          {" "}
                          · {run.location || "—"}
                        </span>
                      </TableCell>
                      <TableCell className="text-center text-sm text-muted-foreground">
                        {formatDate(run.generated_at)}
                      </TableCell>
                      <TableCell className="text-center text-sm font-medium text-joveo-navy">
                        {run.total_postings}
                      </TableCell>
                      <TableCell className="text-center">
                        <RunStatusPill status={run.status} totalPostings={run.total_postings} />
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate(`/report/${run.run_id}`)}
                        >
                          Open <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
