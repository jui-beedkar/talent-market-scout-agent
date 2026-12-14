export type HiringOutlookLabel = "Favourable" | "Competitive" | "Hard to fill";
export type ConfidenceLevel = "High" | "Medium" | "Low";
export type WorkMode = "remote" | "hybrid" | "onsite" | "unspecified";

export interface HiringRequest {
  role: string;
  location: string;
  seniority?: string | null;
  work_mode?: WorkMode;
  preferred_currency?: string | null;
  target_postings?: number;
}

export interface MarketInsight {
  statement: string;
  confidence: ConfidenceLevel;
  posting_count: number;
  evidence_note: string;
}

export interface SalaryBandStats {
  currency: string;
  period: string;
  salary_kind: string;
  posting_count: number;
  posting_ids: string[];
  min_value: number;
  p25_value: number;
  median_value: number;
  p75_value: number;
  max_value: number;
}

export interface CompensationSummary {
  total_postings: number;
  disclosed_comparable_count: number;
  disclosed_unknown_period_count: number;
  predicted_count: number;
  missing_salary_count: number;
  disclosed_share: number;
  disclosed_bands: SalaryBandStats[];
  predicted_bands: SalaryBandStats[];
  notes: string[];
}

export interface EmployerCount {
  company: string;
  posting_count: number;
  posting_ids: string[];
}

export interface SkillCount {
  skill: string;
  posting_count: number;
  share_of_postings: number;
  variants_merged: string[];
  posting_ids: string[];
}

export type MarketAnalytics = {
  total_postings: number;
  recency_counts: Record<string, number>;
  top_employers: EmployerCount[];
  compensation: CompensationSummary;
  top_skills: SkillCount[];
  sample_limitations: string[];
};

export interface HiringOutlook {
  label: HiringOutlookLabel;
  reason: string;
}

export interface HiringRecommendation {
  suggested_title: string;
  salary_band_guidance: string;
  lead_skills: string[];
}

export interface MarketBrief {
  role: string;
  location: string;
  summary: string;
  insights: MarketInsight[];
  recommendations: HiringRecommendation;
  hiring_outlook: HiringOutlook;
  run_notes: string[];
  generated_at: string;
}

export interface RunArtifacts {
  run_id: string;
  metadata: any;
  brief: MarketBrief | null;
  analytics: MarketAnalytics | null;
  postings: any[];
  transcript: any;
}

export interface AnalysisState {
  run_id: string;
  status: string;
  stage: string | null;
  stages: string[];
  interrupt_payload: any | null;
  error: string | null;
  postings_count: number;
  confidence_level: string | null;
  hiring_outlook: HiringOutlook | null;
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
