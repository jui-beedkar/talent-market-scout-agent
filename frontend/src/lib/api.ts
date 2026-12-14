import type { HiringOutlookLabel } from "@/lib/types";

const BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== "undefined" ? window.location.origin : "") ||
  "http://localhost:8000";

type Json = Record<string, unknown> | Array<unknown> | string | number | boolean | null;

async function request<T = Json>(path: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json", ...(opts?.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    let detail = "Request failed.";
    try {
      const body = (await res.json()) as { detail?: string };
      detail = body.detail || detail;
    } catch {
      // ignore parse errors
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null as unknown as T;
  return (await res.json()) as T;
}

export interface AnalysisStartRequest {
  role: string;
  location: string;
  seniority?: string | null;
  work_mode?: string;
  currency?: string | null;
  target_postings?: number;
}

export interface AnalysisStartResponse {
  run_id: string;
  status: string;
  internal_run_id: string | null;
  interrupt_payload: any | null;
  error: string | null;
}

export interface ResumeRequest {
  answers: Record<string, string>;
}

export interface AnalysisResponse {
  run_id: string;
  status: string;
  internal_run_id: string | null;
  stage: string | null;
  stages: string[];
  interrupt_payload: any | null;
  error: string | null;
  postings_count: number;
  confidence_level: string | null;
  hiring_outlook: { label: HiringOutlookLabel; reason: string } | null;
}

export interface RunSummary {
  run_id: string;
  status: string;
  role: string | null;
  location: string | null;
  total_postings: number;
  generated_at: string | null;
}

export interface DashboardMetrics {
  total_runs: number;
  completed_analyses: number;
  total_postings: number;
  markets_analyzed: number;
  zero_posting_runs: number;
  failed_runs: number;
  latest_analysis_date: string | null;
}

export interface Posting {
  posting_id: string;
  source: string;
  provider_job_id: string | null;
  title: string;
  company: string | null;
  location: string | null;
  country_code: string | null;
  created_at: string | null;
  posted_raw: string | null;
  url: string | null;
  description: string;
  category: string | null;
  contract_type: string | null;
  contract_time: string | null;
  experience_years: string | null;
  skills: string[];
  is_government: boolean | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: string;
  salary_is_predicted: boolean | null;
  source_attributions: Array<{
    source: string;
    provider_job_id: string | null;
    url: string | null;
  }>;
}

export const api = {
  startAnalysis: (payload: AnalysisStartRequest): Promise<AnalysisStartResponse> =>
    request<AnalysisStartResponse>("/api/analyses", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resumeAnalysis: (runId: string, answers: Record<string, string>): Promise<AnalysisStartResponse> =>
    request<AnalysisStartResponse>(`/api/analyses/${runId}/resume`, {
      method: "POST",
      body: JSON.stringify({ answers }),
    }),

  getAnalysis: (runId: string): Promise<AnalysisResponse> =>
    request<AnalysisResponse>(`/api/analyses/${runId}`),

  listAnalyses: (): Promise<RunSummary[]> => request<RunSummary[]>("/api/analyses"),

  getReport: (runId: string): Promise<any> =>
    request<any>(`/api/analyses/${runId}/report`),

  getPostings: (runId: string): Promise<Posting[]> =>
    request<Posting[]>(`/api/analyses/${runId}/postings`),

  getAnalytics: (runId: string): Promise<any> =>
    request<any>(`/api/analyses/${runId}/analytics`),

  getDashboardMetrics: (): Promise<DashboardMetrics> =>
    request<DashboardMetrics>("/api/dashboard/metrics"),
};
