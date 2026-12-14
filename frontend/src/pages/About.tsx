"use client";

import { Calculator, Database, MessagesSquare, ShieldCheck, Workflow } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";

const STEPS: { title: string; body: string }[] = [
  {
    title: "Understand the request",
    body: "The agent checks whether the role and location are specific enough to search. A vague request is flagged before any data is gathered.",
  },
  {
    title: "Ask you when needed",
    body: "If the request is ambiguous, the agent pauses and asks one to three targeted questions. Your answers resume the same analysis — nothing is restarted.",
  },
  {
    title: "Plan the search",
    body: "It drafts a search plan: title variants, the target location and country, and how many postings to aim for.",
  },
  {
    title: "Retrieve postings",
    body: "It calls a live jobs API through a tool, then normalises and removes duplicate postings. If too few are found, it broadens the search and tries again.",
  },
  {
    title: "Analyse the market",
    body: "Demand, top employers, salary bands, posting recency and in-demand skills are computed from the retrieved postings alone.",
  },
  {
    title: "Write the brief",
    body: "The result is a structured market brief with a confidence level and a hiring outlook you can hand to a client.",
  },
];

const FACTS: { icon: typeof MessagesSquare; title: string; body: string }[] = [
  {
    icon: MessagesSquare,
    title: "Human clarification",
    body: "When a request is ambiguous — for example “Engineer in Texas” — the workflow pauses and shows you the agent's actual questions. Submitting your answers continues the exact same run, so your original request is never lost.",
  },
  {
    icon: Database,
    title: "Where the data comes from",
    body: "Postings come from a live jobs API integrated as a tool. The agent decides when to call it. If the provider does not cover your market, the report states that limitation instead of returning irrelevant results.",
  },
  {
    icon: Calculator,
    title: "How metrics are calculated",
    body: "Every metric is computed from real, de-duplicated postings — nothing is invented. Currencies and salary periods are never mixed, and missing fields are excluded rather than estimated. Employer-disclosed and estimated salaries are kept separate.",
  },
  {
    icon: ShieldCheck,
    title: "Confidence and outlook",
    body: "Each insight carries a High, Medium or Low confidence tag with a reason, based on how much evidence backs it. The hiring outlook is exactly one of Favourable, Competitive or Hard to fill, and is marked provisional when evidence is thin.",
  },
];

const TECH = [
  "Python",
  "LangGraph",
  "LangChain",
  "Google Gemini",
  "Pydantic",
  "FastAPI",
  "React",
  "TypeScript",
  "Tailwind CSS",
];

export default function About() {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-joveo-navy">How it works</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
          Talent Market Scout turns a hiring request into an evidence-backed market brief. Here is
          what happens between the two.
        </p>
      </div>

      <Card>
        <CardContent className="p-6">
          <div className="mb-5 flex items-center gap-2">
            <Workflow className="h-4 w-4 text-joveo-indigo" />
            <h2 className="text-base font-semibold text-joveo-navy">The analysis, step by step</h2>
          </div>
          <ol className="space-y-5">
            {STEPS.map((step, i) => (
              <li key={step.title} className="flex gap-4">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-joveo-indigo-soft text-xs font-semibold text-joveo-indigo">
                  {i + 1}
                </span>
                <div>
                  <p className="text-sm font-medium text-joveo-navy">{step.title}</p>
                  <p className="mt-0.5 text-sm leading-relaxed text-muted-foreground">{step.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="divide-y divide-border p-6">
          {FACTS.map((fact) => (
            <div key={fact.title} className="flex gap-4 py-5 first:pt-0 last:pb-0">
              <fact.icon className="mt-0.5 h-4 w-4 shrink-0 text-joveo-indigo" />
              <div>
                <p className="text-sm font-medium text-joveo-navy">{fact.title}</p>
                <p className="mt-0.5 text-sm leading-relaxed text-muted-foreground">{fact.body}</p>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <div>
        <h2 className="text-sm font-medium text-joveo-navy">Built with</h2>
        <div className="mt-3 flex flex-wrap gap-2">
          {TECH.map((t) => (
            <span
              key={t}
              className="rounded-full border border-border bg-card px-3 py-1 text-xs font-medium text-muted-foreground"
            >
              {t}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
