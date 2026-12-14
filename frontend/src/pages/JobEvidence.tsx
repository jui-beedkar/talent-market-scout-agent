"use client";

import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, ExternalLink, Filter, Info, MapPin, Search, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Posting } from "@/lib/api";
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

function formatSalary(p: Posting) {
  const { salary_min: min, salary_max: max, salary_currency: currency, salary_period: period } = p;
  if (min === null && max === null) return null;
  const cur = currency ? `${currency} ` : "";
  const low = (min ?? max ?? 0).toLocaleString();
  const range = max !== null && min !== null && max !== min ? `${low} – ${max.toLocaleString()}` : low;
  return `${cur}${range}${period ? ` ${period}` : ""}`.trim();
}

export default function JobEvidence() {
  const { runId } = useParams();
  const [postings, setPostings] = useState<Posting[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [companyFilter, setCompanyFilter] = useState("");

  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    api
      .getPostings(runId)
      .then((p) => {
        if (cancelled) return;
        setPostings(Array.isArray(p) ? p : []);
        setLoading(false);
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message || "Failed to load job evidence.");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [runId]);

  const companies = useMemo(
    () => [...new Set(postings.map((p) => p.company).filter((c): c is string => Boolean(c)))].sort(),
    [postings],
  );

  const sources = useMemo(
    () => [...new Set(postings.map((p) => p.source).filter(Boolean))],
    [postings],
  );

  const filtered = useMemo(() => {
    const s = search.trim().toLowerCase();
    const c = companyFilter.trim().toLowerCase();
    return postings.filter((p) => {
      const matchSearch =
        !s ||
        p.title.toLowerCase().includes(s) ||
        (p.company || "").toLowerCase().includes(s) ||
        (p.location || "").toLowerCase().includes(s) ||
        p.skills.some((sk) => sk.toLowerCase().includes(s));
      const matchCompany = !c || (p.company || "").toLowerCase().includes(c);
      return matchSearch && matchCompany;
    });
  }, [postings, search, companyFilter]);

  if (loading) {
    return (
      <div className="flex h-96 flex-col items-center justify-center">
        <div className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-joveo-indigo border-t-transparent" />
        <p className="text-sm text-muted-foreground">Loading job evidence…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={`/report/${runId}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-joveo-indigo hover:underline"
        >
          <ArrowLeft className="h-4 w-4" /> Back to report
        </Link>
        <h1 className="mt-3 text-2xl font-semibold tracking-tight text-joveo-navy">Job evidence</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
          Every normalized posting this report is based on, with the source it came from.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-joveo-red/25 bg-joveo-red-soft px-4 py-3 text-sm text-joveo-red">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {postings.length === 0 ? (
        <div className="flex items-start gap-3 rounded-xl border border-joveo-amber-border bg-joveo-amber-soft px-4 py-4">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-joveo-amber" />
          <div className="text-sm text-joveo-amber">
            <p className="font-medium">No postings were retrieved for this market</p>
            <p className="mt-0.5 leading-relaxed">
              The configured provider returned no postings for this search. This is a coverage
              limitation of the data source, not evidence that no jobs exist in the market.
            </p>
          </div>
        </div>
      ) : (
        <Card className="overflow-hidden">
          <CardContent className="space-y-4 p-5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
              <span>
                <span className="font-medium text-joveo-navy">{postings.length}</span> posting
                {postings.length === 1 ? "" : "s"}
              </span>
              {sources.length > 0 && (
                <>
                  <span className="text-border">•</span>
                  <span>
                    Source{sources.length === 1 ? "" : "s"}:{" "}
                    <span className="font-medium text-joveo-navy">{sources.join(", ")}</span>
                  </span>
                </>
              )}
            </div>

            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative sm:flex-1">
                <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Search by title, company, location or skill…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="h-10 pl-9"
                />
              </div>
              <div className="relative sm:w-64">
                <Filter className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Filter by company"
                  value={companyFilter}
                  onChange={(e) => setCompanyFilter(e.target.value)}
                  className="h-10 pl-9"
                />
              </div>
              {(search || companyFilter) && (
                <Button
                  variant="ghost"
                  onClick={() => {
                    setSearch("");
                    setCompanyFilter("");
                  }}
                >
                  <X className="h-4 w-4" /> Clear
                </Button>
              )}
            </div>

            {companies.length > 1 && (
              <div className="flex flex-wrap items-center gap-2">
                {companies.slice(0, 8).map((c) => (
                  <button
                    key={c}
                    onClick={() => setCompanyFilter(companyFilter === c ? "" : c)}
                    className={cn(
                      "rounded-full border px-3 py-1 text-xs transition-colors",
                      companyFilter === c
                        ? "border-joveo-indigo bg-joveo-indigo-soft text-joveo-indigo"
                        : "border-border text-muted-foreground hover:bg-secondary",
                    )}
                  >
                    {c}
                  </button>
                ))}
              </div>
            )}

            {filtered.length === 0 ? (
              <p className="py-10 text-center text-sm text-muted-foreground">
                No postings match the current filters.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-border">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead className="min-w-[220px]">Job title</TableHead>
                      <TableHead>Company</TableHead>
                      <TableHead>Location</TableHead>
                      <TableHead>Posted</TableHead>
                      <TableHead>Salary</TableHead>
                      <TableHead className="min-w-[180px]">Skills</TableHead>
                      <TableHead>Source</TableHead>
                      <TableHead className="text-right">Posting</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filtered.map((p) => {
                      const salary = formatSalary(p);
                      return (
                        <TableRow key={p.posting_id}>
                          <TableCell className="font-medium text-joveo-navy">{p.title}</TableCell>
                          <TableCell className="text-muted-foreground">{p.company || "—"}</TableCell>
                          <TableCell className="text-muted-foreground">
                            <span className="inline-flex items-center gap-1">
                              {p.location ? <MapPin className="h-3.5 w-3.5 shrink-0" /> : null}
                              {p.location || "—"}
                            </span>
                          </TableCell>
                          <TableCell className="whitespace-nowrap text-muted-foreground">
                            {p.posted_raw || "—"}
                          </TableCell>
                          <TableCell className="whitespace-nowrap">
                            {salary ? (
                              <span className="text-joveo-navy">
                                {salary}
                                {p.salary_is_predicted && (
                                  <span className="ml-1 text-xs text-muted-foreground">(est.)</span>
                                )}
                              </span>
                            ) : (
                              <span className="text-muted-foreground">Not disclosed</span>
                            )}
                          </TableCell>
                          <TableCell>
                            {p.skills.length === 0 ? (
                              <span className="text-muted-foreground">—</span>
                            ) : (
                              <div className="flex flex-wrap gap-1">
                                {p.skills.slice(0, 4).map((sk) => (
                                  <span
                                    key={sk}
                                    className="rounded border border-border bg-secondary px-1.5 py-0.5 text-xs text-muted-foreground"
                                  >
                                    {sk}
                                  </span>
                                ))}
                                {p.skills.length > 4 && (
                                  <span className="px-1 text-xs text-muted-foreground">
                                    +{p.skills.length - 4}
                                  </span>
                                )}
                              </div>
                            )}
                          </TableCell>
                          <TableCell className="text-muted-foreground">{p.source || "—"}</TableCell>
                          <TableCell className="text-right">
                            {p.url ? (
                              <a
                                href={p.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-sm font-medium text-joveo-indigo hover:underline"
                              >
                                View <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            ) : (
                              <span className="text-muted-foreground">—</span>
                            )}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
