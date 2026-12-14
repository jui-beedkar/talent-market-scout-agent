"use client";

import { useCallback, useRef, useState } from "react";
import { ArrowRight, Check, Info, Loader2, MessageSquareText, Play, Sparkles } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import * as z from "zod";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const WORK_MODES = [
  { label: "Any arrangement", value: "unspecified" },
  { label: "Remote", value: "remote" },
  { label: "Hybrid", value: "hybrid" },
  { label: "On-site", value: "onsite" },
];

const CURRENCIES = [
  { label: "INR — Indian Rupee", value: "INR" },
  { label: "USD — US Dollar", value: "USD" },
  { label: "GBP — British Pound", value: "GBP" },
  { label: "EUR — Euro", value: "EUR" },
];

const schema = z.object({
  role: z.string().min(1, "Add the job title you are hiring for."),
  location: z.string().min(1, "Add the location you are hiring in."),
  seniority: z.string().optional(),
  work_mode: z.string(),
  currency: z.string().optional(),
});

type FormValues = z.infer<typeof schema>;

type Status = "idle" | "running" | "clarifying" | "complete" | "error";

/**
 * The seven user-facing steps. Each maps to the backend stage labels derived by
 * the API from the actual graph state (app/api/__init__.py). A step is "done"
 * only when the backend reports its label as reached — never inferred in React.
 */
const STEPS: { labels: string[]; title: string; message: string }[] = [
  {
    labels: ["Understanding hiring request"],
    title: "Request received",
    message: "Sending your request to the analysis agent.",
  },
  {
    labels: ["Checking request clarity"],
    title: "Clarity assessment",
    message: "Checking whether your request is specific enough to search.",
  },
  {
    labels: ["Planning job search"],
    title: "Search planning",
    message: "Preparing the job search.",
  },
  {
    labels: ["Retrieving job postings"],
    title: "Job retrieval",
    message: "Searching available job sources.",
  },
  {
    labels: ["Normalizing and deduplicating results"],
    title: "Deduplication",
    message: "Processing and de-duplicating retrieved postings.",
  },
  {
    labels: ["Analyzing market data"],
    title: "Market analysis",
    message: "Calculating market insights.",
  },
  {
    labels: ["Generating market brief"],
    title: "Report generation",
    message: "Preparing your report.",
  },
];

/** A non-authoritative UI hint, based only on the wording of the question. */
function exampleFor(question: string): string {
  const q = question.toLowerCase();
  if (/location|city|state|region|area|country|where/.test(q)) return "e.g. Austin, Texas";
  if (/role|title|position|engineer|developer|manager|specialis|specializ|discipline|field/.test(q))
    return "e.g. Backend Software Engineer";
  if (/remote|hybrid|on-?site|arrangement|work mode/.test(q)) return "e.g. Remote";
  if (/salary|pay|currency|compensation/.test(q)) return "e.g. USD, annual";
  return "Keep it short and specific.";
}

function ProgressStepper({
  stages,
  status,
}: {
  stages: string[];
  status: Status;
}) {
  const doneFlags = STEPS.map((s) => s.labels.some((l) => stages.includes(l)));
  const firstPending = doneFlags.findIndex((d) => !d);
  const activeMessage =
    status === "clarifying"
      ? "Waiting for your answers before searching."
      : firstPending >= 0
        ? STEPS[firstPending].message
        : "Finalising…";

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        {status === "running" && (
          <Loader2 className="h-4 w-4 animate-spin text-joveo-indigo" />
        )}
        <span>{activeMessage}</span>
      </div>
      <ol className="space-y-1">
        {STEPS.map((step, i) => {
          const done = doneFlags[i];
          const active = !done && i === firstPending;
          const waiting = active && status === "clarifying";
          return (
            <li key={step.title} className="flex items-center gap-3 py-1.5">
              <span
                className={cn(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-medium",
                  done && "border-joveo-teal bg-joveo-teal text-white",
                  waiting && "border-joveo-amber-border bg-joveo-amber-soft text-joveo-amber",
                  active && !waiting && "border-joveo-indigo bg-joveo-indigo-soft text-joveo-indigo",
                  !done && !active && "border-border bg-card text-muted-foreground",
                )}
              >
                {done ? (
                  <Check className="h-3.5 w-3.5" />
                ) : active && !waiting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  i + 1
                )}
              </span>
              <span
                className={cn(
                  "text-sm",
                  done ? "text-muted-foreground" : active ? "font-medium text-joveo-navy" : "text-muted-foreground",
                )}
              >
                {step.title}
              </span>
              {done && <span className="text-xs font-medium text-joveo-teal">Done</span>}
              {waiting && <span className="text-xs font-medium text-joveo-amber">Waiting</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export default function NewAnalysis() {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      role: "",
      location: "",
      seniority: "",
      work_mode: "unspecified",
      currency: undefined,
    },
  });

  const [status, setStatus] = useState<Status>("idle");
  const [runId, setRunId] = useState<string | null>(null);
  const [internalRunId, setInternalRunId] = useState<string | null>(null);
  const [interruptPayload, setInterruptPayload] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [stages, setStages] = useState<string[]>([]);
  const [postingsCount, setPostingsCount] = useState(0);
  const [confidenceLevel, setConfidenceLevel] = useState<string | null>(null);
  const [hiringOutlook, setHiringOutlook] = useState<any>(null);
  const [formData, setFormData] = useState<FormValues | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});

  const isPollingRef = useRef<boolean>(false);

  const pollStatus = useCallback(async (id: string) => {
    if (isPollingRef.current) return;
    isPollingRef.current = true;
    try {
      while (isPollingRef.current) {
        const res = await api.getAnalysis(id);
        setStages(res.stages);
        setPostingsCount(res.postings_count);
        setConfidenceLevel(res.confidence_level);
        setHiringOutlook(res.hiring_outlook);

        if (res.status === "clarifying") {
          setStatus("clarifying");
          setInterruptPayload(res.interrupt_payload);
          return;
        }
        if (res.status === "complete") {
          setStatus("complete");
          setInternalRunId(res.internal_run_id);
          return;
        }
        if (res.status === "error") {
          setStatus("error");
          setError(res.error || "Analysis failed.");
          return;
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
    } catch (err: any) {
      setStatus("error");
      setError(err.message || "Failed to check analysis status.");
    } finally {
      isPollingRef.current = false;
    }
  }, []);

  const onSubmit = async (values: FormValues) => {
    setError(null);
    setStatus("running");
    setStages([]);
    setPostingsCount(0);
    setConfidenceLevel(null);
    setHiringOutlook(null);
    setInterruptPayload(null);
    setFormData(values);
    setAnswers({});

    try {
      const res = await api.startAnalysis({
        role: values.role,
        location: values.location,
        seniority: values.seniority || undefined,
        work_mode: values.work_mode,
        currency: values.currency || undefined,
        target_postings: 50,
      });
      setRunId(res.run_id);
      if (res.status === "clarifying") {
        setStatus("clarifying");
        setInterruptPayload(res.interrupt_payload);
      } else if (res.status === "complete") {
        setStatus("complete");
        setInternalRunId(res.internal_run_id);
      } else if (res.status === "error") {
        setStatus("error");
        setError(res.error || "Failed to start analysis.");
      } else {
        void pollStatus(res.run_id);
      }
    } catch (err: any) {
      setStatus("error");
      setError(err.message || "Failed to start analysis.");
    }
  };

  const handleResume = async () => {
    if (!runId) return;
    // Only send answers the user actually filled in.
    const payload: Record<string, string> = {};
    Object.entries(answers).forEach(([k, v]) => {
      if (v.trim()) payload[k] = v.trim();
    });
    if (Object.keys(payload).length === 0) return;

    setStatus("running");
    setInterruptPayload(null);
    try {
      const res = await api.resumeAnalysis(runId, payload);
      if (res.status === "clarifying") {
        setStatus("clarifying");
        setInterruptPayload(res.interrupt_payload);
      } else if (res.status === "complete") {
        setStatus("complete");
        setInternalRunId(res.internal_run_id);
      } else if (res.status === "error") {
        setStatus("error");
        setError(res.error || "Failed to resume analysis.");
      } else {
        void pollStatus(runId);
      }
    } catch (err: any) {
      setStatus("error");
      setError(err.message || "Failed to resume analysis.");
    }
  };

  /* ---------------------------------------------------------------- form */
  const renderForm = () => (
    <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-6">
      <div className="grid gap-5 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="role">
            Job title or role <span className="text-joveo-red">*</span>
          </Label>
          <Input
            id="role"
            placeholder="e.g. Data Analyst"
            {...form.register("role")}
          />
          <p
            className={cn(
              "text-xs",
              form.formState.errors.role ? "text-joveo-red" : "text-muted-foreground",
            )}
          >
            {form.formState.errors.role?.message ??
              "Be specific — e.g. “Senior Backend Engineer” rather than “Engineer”."}
          </p>
        </div>
        <div className="space-y-2">
          <Label htmlFor="location">
            Location <span className="text-joveo-red">*</span>
          </Label>
          <Input
            id="location"
            placeholder="e.g. Bangalore"
            {...form.register("location")}
          />
          <p
            className={cn(
              "text-xs",
              form.formState.errors.location ? "text-joveo-red" : "text-muted-foreground",
            )}
          >
            {form.formState.errors.location?.message ??
              "City or region where you are hiring."}
          </p>
        </div>
      </div>

      <div className="grid gap-5 sm:grid-cols-3">
        <div className="space-y-2">
          <Label htmlFor="seniority">Seniority (optional)</Label>
          <Input
            id="seniority"
            placeholder="e.g. Senior, Lead"
            {...form.register("seniority")}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="work_mode">Work arrangement (optional)</Label>
          <Select
            onValueChange={(v) => form.setValue("work_mode", v)}
            defaultValue="unspecified"
          >
            <SelectTrigger id="work_mode" className="w-full">
              <SelectValue placeholder="Any arrangement" />
            </SelectTrigger>
            <SelectContent>
              {WORK_MODES.map((m) => (
                <SelectItem key={m.value} value={m.value}>
                  {m.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label htmlFor="currency">Currency (optional)</Label>
          <Select
            onValueChange={(v) => form.setValue("currency", v === "none" ? undefined : v)}
            defaultValue="none"
          >
            <SelectTrigger id="currency" className="w-full">
              <SelectValue placeholder="Not specified" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Not specified</SelectItem>
              {CURRENCIES.map((c) => (
                <SelectItem key={c.value} value={c.value}>
                  {c.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <Button
        type="submit"
        disabled={status === "running"}
        size="lg"
        className="w-full bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
      >
        <Play className="h-4 w-4" /> Start analysis
      </Button>
    </form>
  );

  /* ------------------------------------------------------ clarification */
  const renderClarifying = () => {
    const questions: string[] = interruptPayload?.questions || [];
    const ambiguities: string[] = interruptPayload?.ambiguities || [];
    const answeredCount = Object.values(answers).filter((v) => v.trim()).length;

    return (
      <Card>
        <CardHeader>
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1.5">
              <CardTitle className="flex items-center gap-2 text-lg text-joveo-navy">
                <MessageSquareText className="h-5 w-5 text-joveo-indigo" />
                A little more detail will improve your results
              </CardTitle>
              <CardDescription className="text-sm">
                {formData?.role} · {formData?.location}
              </CardDescription>
            </div>
            <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-joveo-amber-border bg-joveo-amber-soft px-2.5 py-1 text-xs font-medium text-joveo-amber">
              <span className="h-1.5 w-1.5 rounded-full bg-joveo-amber" />
              Agent is waiting
            </span>
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="rounded-lg border border-border bg-secondary/60 px-4 py-3 text-sm text-muted-foreground">
            The agent needs to clarify a few points before it can search reliably. Your answers
            continue this same analysis — the original request and thread are preserved.
          </div>

          {ambiguities.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                What looks ambiguous
              </p>
              <ul className="list-inside list-disc space-y-1 text-sm text-muted-foreground">
                {ambiguities.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-4">
            {questions.map((q, i) => {
              const key = `answer_${i + 1}`;
              return (
                <div key={key} className="space-y-2">
                  <p className="text-sm font-medium text-joveo-navy">{q}</p>
                  <Input
                    value={answers[key] || ""}
                    placeholder={exampleFor(q)}
                    onChange={(e) =>
                      setAnswers((prev) => ({ ...prev, [key]: e.target.value }))
                    }
                  />
                </div>
              );
            })}
          </div>
        </CardContent>
        <div className="flex items-center justify-between gap-3 border-t border-border px-6 py-4">
          <Button variant="outline" onClick={() => setStatus("idle")}>
            Cancel
          </Button>
          <Button
            onClick={handleResume}
            disabled={answeredCount === 0}
            className="bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
          >
            Continue analysis <ArrowRight className="h-4 w-4" />
          </Button>
        </div>
      </Card>
    );
  };

  /* ------------------------------------------------------------ running */
  const renderRunning = () => (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg text-joveo-navy">
          <Sparkles className="h-5 w-5 text-joveo-indigo" />
          Analysing the market
        </CardTitle>
        <CardDescription className="text-sm">
          {formData?.role} · {formData?.location}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ProgressStepper stages={stages} status={status} />
      </CardContent>
    </Card>
  );

  const confidenceTone = (level: string | null) =>
    level === "High"
      ? "text-joveo-teal"
      : level === "Medium"
        ? "text-joveo-indigo"
        : level === "Low"
          ? "text-joveo-amber"
          : "text-muted-foreground";

  /* ----------------------------------------------------------- complete */
  const renderComplete = () => (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg text-joveo-navy">
          <Check className="h-5 w-5 text-joveo-teal" />
          Analysis complete
        </CardTitle>
        <CardDescription className="text-sm">
          Your market report is ready to open.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Role</p>
            <p className="mt-1 font-medium text-joveo-navy">{formData?.role}</p>
          </div>
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Location</p>
            <p className="mt-1 font-medium text-joveo-navy">{formData?.location}</p>
          </div>
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">
              Postings analysed
            </p>
            <p className="mt-1 font-semibold text-joveo-navy">{postingsCount}</p>
          </div>
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Confidence</p>
            <p className={cn("mt-1 font-semibold", confidenceTone(confidenceLevel))}>
              {confidenceLevel || "—"}
            </p>
          </div>
        </div>

        {postingsCount === 0 && (
          <div className="flex items-start gap-2 rounded-lg border border-joveo-amber-border bg-joveo-amber-soft px-4 py-3 text-sm text-joveo-amber">
            <Info className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              No postings were returned by the configured provider for this market. The report is
              still available and explains the coverage limitation.
            </span>
          </div>
        )}

        {hiringOutlook && (
          <div className="rounded-lg border border-border bg-secondary/60 p-4">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">Hiring outlook</p>
            <p className="mt-1 font-semibold text-joveo-navy">{hiringOutlook.label}</p>
            <p className="mt-1 text-sm text-muted-foreground">{hiringOutlook.reason}</p>
          </div>
        )}

        <div>
          <p className="mb-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Steps completed
          </p>
          <ProgressStepper stages={stages} status="complete" />
        </div>
      </CardContent>
      <div className="border-t border-border px-6 py-4">
        <Button
          onClick={() => (window.location.href = `/report/${internalRunId || runId}`)}
          className="bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
        >
          View full report <ArrowRight className="h-4 w-4" />
        </Button>
      </div>
    </Card>
  );

  /* -------------------------------------------------------------- error */
  const renderError = () => (
    <Card className="border-joveo-red/30">
      <CardHeader>
        <CardTitle className="text-lg text-joveo-red">Analysis failed</CardTitle>
        <CardDescription className="text-sm">
          The agent could not complete this analysis. No API keys or secrets are shown here.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <p className="rounded-lg border border-joveo-red/20 bg-joveo-red-soft px-4 py-3 text-sm text-joveo-red">
          {error}
        </p>
      </CardContent>
      <div className="border-t border-border px-6 py-4">
        <Button
          onClick={() => setStatus("idle")}
          className="bg-joveo-indigo text-white hover:bg-joveo-indigo-hover"
        >
          Try again
        </Button>
      </div>
    </Card>
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-joveo-navy">New Analysis</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Describe the role and location you are hiring for. The agent will assess whether it has
          enough detail, then build an evidence-backed market brief.
        </p>
      </div>

      {status === "idle" && (
        <Card>
          <CardHeader>
            <CardTitle className="text-lg text-joveo-navy">Hiring request</CardTitle>
            <CardDescription className="text-sm">
              Only the role and location are required. The rest is optional.
            </CardDescription>
          </CardHeader>
          <CardContent>{renderForm()}</CardContent>
        </Card>
      )}

      {status === "running" && renderRunning()}
      {status === "clarifying" && renderClarifying()}
      {status === "complete" && renderComplete()}
      {status === "error" && renderError()}
    </div>
  );
}
