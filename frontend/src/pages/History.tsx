"use client";

import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Plus, Search } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  RunStatusPill,
  runStatusCategory,
  type RunStatusCategory,
} from "@/components/dashboard/RunStatusPill";
import type { RunSummary } from "@/lib/api";

type StatusFilter = "all" | RunStatusCategory;

const STATUS_FILTERS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "completed", label: "Completed" },
  { value: "no_postings", label: "No postings" },
  { value: "awaiting", label: "Awaiting answers" },
  { value: "running", label: "Running" },
  { value: "failed", label: "Failed" },
];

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

export default function History() {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");

  useEffect(() => {
    let cancelled = false;
    api
      .listAnalyses()
      .then((data) => {
        if (cancelled) return;
        setRuns(Array.isArray(data) ? data : []);
        setLoading(false);
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message || "Failed to load history.");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const counts = useMemo(() => {
    const base: Record<StatusFilter, number> = {
      all: runs.length,
      completed: 0,
      no_postings: 0,
      awaiting: 0,
      running: 0,
      failed: 0,
      unknown: 0,
    };
    for (const r of runs) base[runStatusCategory(r.status, r.total_postings)] += 1;
    return base;
  }, [runs]);

  const filtered = useMemo(() => {
    const s = search.trim().toLowerCase();
    return runs.filter((r) => {
      const matchSearch =
        !s ||
        (r.role || "").toLowerCase().includes(s) ||
        (r.location || "").toLowerCase().includes(s);
      const matchStatus =
        statusFilter === "all" || runStatusCategory(r.status, r.total_postings) === statusFilter;
      return matchSearch && matchStatus;
    });
  }, [runs, search, statusFilter]);

  if (loading) {
    return (
      <div className="flex h-96 flex-col items-center justify-center">
        <div className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-joveo-indigo border-t-transparent" />
        <p className="text-sm text-muted-foreground">Loading history…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-joveo-navy">
            Analysis history
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Every market analysis you have run, newest first.
          </p>
        </div>
        <Button
          onClick={() => navigate("/new-analysis")}
          className="shrink-0 bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
        >
          <Plus className="h-4 w-4" /> New analysis
        </Button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-joveo-red/25 bg-joveo-red-soft px-4 py-3 text-sm text-joveo-red">
          <span>{error}</span>
        </div>
      )}

      {runs.length === 0 ? (
        <Card>
          <CardContent className="py-16 text-center">
            <p className="text-sm font-medium text-joveo-navy">No analyses yet</p>
            <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
              Run a market analysis to generate a report. Completed analyses are saved here
              automatically.
            </p>
            <Button
              className="mt-5 bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
              onClick={() => navigate("/new-analysis")}
            >
              Create your first analysis
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <CardContent className="space-y-4 p-5">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="relative w-full lg:max-w-sm">
                <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Search by role or location…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="h-10 pl-9"
                />
              </div>
              <div className="flex flex-wrap gap-2">
                {STATUS_FILTERS.map((f) => {
                  const active = statusFilter === f.value;
                  return (
                    <button
                      key={f.value}
                      onClick={() => setStatusFilter(f.value)}
                      className={cn(
                        "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
                        active
                          ? "border-joveo-indigo bg-joveo-indigo-soft text-joveo-indigo"
                          : "border-border text-muted-foreground hover:bg-secondary",
                      )}
                    >
                      {f.label}
                      <span className={cn("ml-1.5", active ? "text-joveo-indigo/70" : "text-muted-foreground/70")}>
                        {counts[f.value]}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {filtered.length === 0 ? (
              <p className="py-12 text-center text-sm text-muted-foreground">
                No analyses match the current filters.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-border">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Role &amp; location</TableHead>
                      <TableHead className="w-32">Date</TableHead>
                      <TableHead className="w-24 text-center">Postings</TableHead>
                      <TableHead className="w-40">Status</TableHead>
                      <TableHead className="w-32 text-right">Report</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filtered.map((run) => {
                      const category = runStatusCategory(run.status, run.total_postings);
                      const canOpen = category === "completed" || category === "no_postings";
                      return (
                        <TableRow key={run.run_id}>
                          <TableCell className="font-medium text-joveo-navy">
                            {run.role || "—"}
                            <span className="font-normal text-muted-foreground">
                              {" "}
                              · {run.location || "—"}
                            </span>
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {formatDate(run.generated_at)}
                          </TableCell>
                          <TableCell className="text-center font-medium text-joveo-navy">
                            {run.total_postings}
                          </TableCell>
                          <TableCell>
                            <RunStatusPill
                              status={run.status}
                              totalPostings={run.total_postings}
                            />
                          </TableCell>
                          <TableCell className="text-right">
                            {canOpen ? (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => navigate(`/report/${run.run_id}`)}
                              >
                                Open report <ArrowRight className="h-3.5 w-3.5" />
                              </Button>
                            ) : (
                              <span className="text-xs text-muted-foreground">No report</span>
                            )}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </div>
            )}

            <p className="text-xs text-muted-foreground">
              Completed = finished with postings. No postings = finished but the provider returned
              none. Both are saved analyses.
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
