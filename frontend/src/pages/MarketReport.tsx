"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowLeft, ExternalLink, Info } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import type { MarketBrief, MarketAnalytics } from "@/lib/types";
import type { Posting } from "@/lib/api";

const CHART_COLORS = ["#111936", "#5246C8", "#0E9C8B", "#6CBBCB", "#8A80E0"];

/* ------------------------------------------------------------------ atoms */

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="border-t border-border pt-6">
      <h2 className="text-base font-semibold tracking-tight text-joveo-navy">{title}</h2>
      {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

type Tone = "default" | "teal" | "amber" | "indigo";

function Stat({
  label,
  value,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  tone?: Tone;
}) {
  const tones: Record<Tone, string> = {
    default: "text-joveo-navy",
    teal: "text-joveo-teal",
    amber: "text-joveo-amber",
    indigo: "text-joveo-indigo",
  };
  return (
    <div className="rounded-lg border border-border bg-card p-4">
      <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className={cn("mt-1.5 text-xl font-semibold tracking-tight", tones[tone])}>{value}</p>
    </div>
  );
}

function EmptyNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-secondary/40 px-4 py-4 text-sm text-muted-foreground">
      {children}
    </div>
  );
}

const outlookTone = (label: string): Tone =>
  label === "Favourable" ? "teal" : label === "Hard to fill" ? "amber" : "indigo";

const confidenceTone = (level: string): Tone =>
  level === "High" ? "teal" : level === "Low" ? "amber" : "indigo";

/* ------------------------------------------------------------------- page */

export default function MarketReport() {
  const { runId } = useParams();
  const [brief, setBrief] = useState<MarketBrief | null>(null);
  const [analytics, setAnalytics] = useState<MarketAnalytics | null>(null);
  const [postings, setPostings] = useState<Posting[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    const load = async () => {
      try {
        const [b, a, p] = await Promise.all([
          api.getReport(runId),
          api.getAnalytics(runId),
          api.getPostings(runId),
        ]);
        if (cancelled) return;
        setBrief(b);
        setAnalytics(a);
        setPostings(Array.isArray(p) ? p : []);
        setLoading(false);
      } catch (err: any) {
        if (cancelled) return;
        setError(err.message || "Failed to load report.");
        setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [runId]);

  if (loading) {
    return (
      <div className="flex h-96 flex-col items-center justify-center">
        <div className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-joveo-indigo border-t-transparent" />
        <p className="text-sm text-muted-foreground">Loading report…</p>
      </div>
    );
  }

  if (error || !brief) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold tracking-tight text-joveo-navy">
          Report not available
        </h1>
        <p className="text-sm text-muted-foreground">
          {error || "This report could not be found."}
        </p>
        <Link to="/history">
          <Button variant="outline">
            <ArrowLeft className="h-4 w-4" /> Back to history
          </Button>
        </Link>
      </div>
    );
  }

  const totalPostings = analytics?.total_postings ?? postings.length;
  const confidenceLevel = brief.insights.find((i) => i.confidence)?.confidence || "Low";
  const outlook = brief.hiring_outlook;
  const disclosedBands = analytics?.compensation.disclosed_bands || [];
  const predictedBands = analytics?.compensation.predicted_bands || [];
  const recency = analytics?.recency_counts || {};
  const recencyData = Object.entries(recency).map(([name, value]) => ({ name, value }));
  const zeroPostings = totalPostings === 0;

  const formatDate = (iso?: string | null) => {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return iso.slice(0, 16);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Link
            to="/history"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-joveo-indigo"
          >
            <ArrowLeft className="h-4 w-4" /> Back to history
          </Link>
          <h1 className="mt-3 text-2xl font-semibold tracking-tight text-joveo-navy sm:text-3xl">
            {brief.role} <span className="font-normal text-muted-foreground">in</span>{" "}
            {brief.location}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Generated {formatDate(brief.generated_at)} · Run {runId?.slice(0, 8)}
          </p>
        </div>
        <Link to={`/evidence/${runId}`}>
          <Button variant="outline">
            View job evidence <ExternalLink className="h-4 w-4" />
          </Button>
        </Link>
      </div>

      {zeroPostings && (
        <div className="flex items-start gap-2 rounded-xl border border-joveo-amber-border bg-joveo-amber-soft px-4 py-3.5 text-sm text-joveo-amber">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            No postings were returned by the configured provider for this market. This is a coverage
            limitation, <strong className="font-medium">not</strong> evidence that the market is
            weak. The findings below are limited to what was actually retrieved.
          </span>
        </div>
      )}

      {/* Summary */}
      <div className="rounded-xl border border-border bg-card p-6">
        <p className="text-xs font-medium uppercase tracking-wide text-joveo-indigo">Summary</p>
        <p className="mt-2 text-base leading-relaxed text-joveo-navy">{brief.summary}</p>
        <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Postings analysed" value={totalPostings} />
          <Stat label="Hiring outlook" value={outlook.label} tone={outlookTone(outlook.label)} />
          <Stat label="Confidence" value={confidenceLevel} tone={confidenceTone(confidenceLevel)} />
          <Stat
            label="Distinct skills"
            value={analytics?.top_skills.length ?? 0}
          />
        </div>
        <p className="mt-4 text-sm text-muted-foreground">
          <span className="font-medium text-joveo-navy">Outlook:</span> {outlook.reason}
        </p>
      </div>

      {/* Demand */}
      <Section
        title="Market demand"
        description="Employers hiring and how recent the postings are."
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <Stat label="Total postings" value={totalPostings} />
          <Stat label="Distinct employers" value={analytics?.top_employers.length ?? 0} />
          <Stat label="Recency buckets" value={recencyData.length} />
        </div>

        <div className="mt-4 grid gap-6 lg:grid-cols-2">
          {analytics?.top_employers && analytics.top_employers.length > 0 ? (
            <div>
              <h3 className="mb-2 text-sm font-medium text-joveo-navy">Top employers</h3>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={analytics.top_employers.slice(0, 8)}
                    layout="vertical"
                    margin={{ left: 8, right: 16 }}
                  >
                    <XAxis type="number" hide />
                    <YAxis
                      type="category"
                      dataKey="company"
                      width={140}
                      tick={{ fontSize: 12, fill: "#5B6479" }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip cursor={{ fill: "#F1F3F7" }} />
                    <Bar dataKey="posting_count" fill="#5246C8" radius={[0, 4, 4, 0]} barSize={16} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          ) : (
            <EmptyNote>No employer data available for this market.</EmptyNote>
          )}

          {recencyData.length > 0 ? (
            <div>
              <h3 className="mb-2 text-sm font-medium text-joveo-navy">Posting recency</h3>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Tooltip />
                    <Pie
                      data={recencyData}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={50}
                      outerRadius={85}
                      paddingAngle={2}
                      label={({ name, value }: any) => `${name}: ${value}`}
                    >
                      {recencyData.map((_, i) => (
                        <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                      ))}
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>
          ) : (
            <EmptyNote>No recency data available for this market.</EmptyNote>
          )}
        </div>
      </Section>

      {/* Compensation */}
      <Section
        title="Compensation"
        description="Employer-disclosed salary bands. Currencies and pay periods are never mixed; unknown-period salaries are excluded from period statistics."
      >
        {disclosedBands.length > 0 ? (
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {disclosedBands.map((band, i) => (
                <div key={i} className="rounded-lg border border-border bg-card p-4">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">
                    {band.salary_kind} · per {band.period}
                  </p>
                  <p className="mt-1.5 text-xl font-semibold tracking-tight text-joveo-navy">
                    {band.currency} {band.median_value.toLocaleString()}
                  </p>
                  <p className="mt-1 text-sm text-muted-foreground">
                    Middle 50%: {band.p25_value.toLocaleString()} – {band.p75_value.toLocaleString()}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Range {band.min_value.toLocaleString()} – {band.max_value.toLocaleString()} ·{" "}
                    {band.posting_count} posting(s)
                  </p>
                </div>
              ))}
            </div>
            <div>
              <p className="text-sm text-joveo-navy">
                <span className="font-semibold">
                  {((analytics?.compensation.disclosed_share || 0) * 100).toFixed(0)}%
                </span>{" "}
                of postings disclose a salary with a known currency and period.
              </p>
              {analytics?.compensation.notes.map((note, i) => (
                <p key={i} className="mt-1 text-sm text-muted-foreground">
                  • {note}
                </p>
              ))}
            </div>
          </div>
        ) : (
          <EmptyNote>
            No employer-disclosed salaries with a known currency and period are available for this
            market. Compensation bands are omitted rather than estimated.
            {analytics?.compensation && (
              <span className="mt-1 block">
                Disclosure rate:{" "}
                {(analytics.compensation.disclosed_share * 100).toFixed(0)}% disclosed ·{" "}
                {analytics.compensation.missing_salary_count} missing.
              </span>
            )}
          </EmptyNote>
        )}

        {predictedBands.length > 0 && (
          <div className="mt-4 rounded-lg border border-joveo-teal/25 bg-joveo-teal-soft p-4">
            <p className="text-xs font-medium uppercase tracking-wide text-joveo-teal">
              API-predicted salary bands (directional only)
            </p>
            <div className="mt-2 space-y-1">
              {predictedBands.map((band, i) => (
                <p key={i} className="text-sm text-joveo-navy">
                  {band.currency} {band.period}: {band.min_value.toLocaleString()} –{" "}
                  {band.max_value.toLocaleString()} ({band.posting_count} posting(s))
                </p>
              ))}
            </div>
          </div>
        )}
      </Section>

      {/* Skills */}
      <Section
        title="Most requested skills"
        description="Each skill is counted at most once per posting; spelling variants are merged."
      >
        {analytics?.top_skills && analytics.top_skills.length > 0 ? (
          <div className="space-y-3">
            {analytics.top_skills.slice(0, 12).map((s) => {
              const pct = Math.round(s.share_of_postings * 100);
              return (
                <div key={s.skill} className="flex items-center gap-4">
                  <span className="w-40 shrink-0 truncate text-sm font-medium text-joveo-navy">
                    {s.skill}
                  </span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-secondary">
                    <div
                      className="h-full rounded-full bg-joveo-indigo"
                      style={{ width: `${Math.max(pct, 2)}%` }}
                    />
                  </div>
                  <span className="w-24 shrink-0 text-right text-sm text-muted-foreground">
                    {s.posting_count} · {pct}%
                  </span>
                </div>
              );
            })}
            {analytics.top_skills.length > 12 && (
              <p className="text-sm text-muted-foreground">
                + {analytics.top_skills.length - 12} more skill(s) recorded.
              </p>
            )}
          </div>
        ) : (
          <EmptyNote>No skills were identified across the retrieved postings.</EmptyNote>
        )}
      </Section>

      {/* Recommendations */}
      <Section title="Recommended hiring approach">
        <div className="grid gap-4 md:grid-cols-3">
          <div className="rounded-lg border border-border bg-card p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Suggested title</p>
            <p className="mt-1.5 font-medium text-joveo-navy">
              {brief.recommendations.suggested_title}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">
              Salary band guidance
            </p>
            <p className="mt-1.5 text-sm text-joveo-navy">
              {brief.recommendations.salary_band_guidance}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Lead skills</p>
            <p className="mt-1.5 text-sm text-joveo-navy">
              {brief.recommendations.lead_skills.length > 0
                ? brief.recommendations.lead_skills.join(", ")
                : "—"}
            </p>
          </div>
        </div>
      </Section>

      {/* Evidence-backed findings */}
      <Section
        title="Evidence-backed findings"
        description="Each finding carries a confidence tag and the number of postings behind it."
      >
        <div className="space-y-3">
          {brief.insights.map((insight, i) => (
            <div key={i} className="rounded-lg border border-border bg-card p-4">
              <div className="flex items-start justify-between gap-3">
                <p className="text-sm font-medium text-joveo-navy">{insight.statement}</p>
                <span
                  className={cn(
                    "shrink-0 rounded-full border px-2.5 py-0.5 text-xs font-medium",
                    insight.confidence === "High" && "border-joveo-teal/25 bg-joveo-teal-soft text-joveo-teal",
                    insight.confidence === "Medium" && "border-joveo-indigo/25 bg-joveo-indigo-soft text-joveo-indigo",
                    insight.confidence === "Low" && "border-joveo-amber-border bg-joveo-amber-soft text-joveo-amber",
                  )}
                >
                  {insight.confidence}
                </span>
              </div>
              <p className="mt-1.5 text-sm text-muted-foreground">{insight.evidence_note}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Based on {insight.posting_count} posting(s)
              </p>
            </div>
          ))}
        </div>
      </Section>

      {/* Sources & limitations */}
      <Section
        title="Data sources, assumptions and limitations"
        description="What this data can and cannot say about the market."
      >
        <div className="space-y-3">
          {analytics?.sample_limitations && analytics.sample_limitations.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-sm text-muted-foreground">
              {analytics.sample_limitations.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No specific limitations were recorded.</p>
          )}
          <div className="rounded-lg border border-border bg-secondary/50 p-4 text-sm text-muted-foreground">
            No data is fabricated: missing salary, date, or location fields are excluded rather than
            inferred. Currencies and pay periods are never mixed, and employer-disclosed salaries are
            kept separate from API-predicted estimates. Demand and outlook are inferred only from
            postings for the requested role and location. A zero-posting result means the configured
            provider returned no results — it does not imply that no jobs exist in the market.
          </div>
        </div>
      </Section>

      {/* Run notes */}
      {brief.run_notes.length > 0 && (
        <Section title="Run notes" description="Original request, clarification, and provenance.">
          <ul className="space-y-1.5">
            {brief.run_notes.map((note, i) => (
              <li key={i} className="text-sm text-muted-foreground">
                • {note}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
