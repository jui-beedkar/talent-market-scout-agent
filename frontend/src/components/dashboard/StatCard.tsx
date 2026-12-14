"use client";

import { cn } from "@/lib/utils";

interface StatCardProps {
  label: string;
  value: string | number;
  sublabel?: string;
  icon: React.ElementType;
  accentColor: "green" | "red" | "purple" | "blue" | "gold";
}

const ACCENT_CONFIG: Record<string, { bg: string; text: string; border: string }> = {
  green: { bg: "bg-joveo-green/10", text: "text-joveo-green", border: "border-joveo-green/20" },
  red: { bg: "bg-red-50", text: "text-red-600", border: "border-red-100" },
  purple: { bg: "bg-joveo-indigo/10", text: "text-joveo-indigo", border: "border-joveo-indigo/20" },
  blue: { bg: "bg-joveo-cyan/15", text: "text-joveo-teal", border: "border-joveo-cyan/30" },
  gold: { bg: "bg-joveo-gold-pale", text: "text-joveo-gold-strong", border: "border-joveo-gold/30" },
};

export function StatCard({
  label,
  value,
  sublabel,
  icon: Icon,
  accentColor = "blue",
}: StatCardProps) {
  const config = ACCENT_CONFIG[accentColor];

  return (
    <div className="rounded-xl border border-border bg-card p-5 transition-all duration-200 hover:border-joveo-indigo/30 hover:shadow-sm">
      <div className="flex items-center justify-between">
        <div className={cn("flex items-center p-2 rounded-lg border", config.bg, config.border)}>
          <Icon className={cn("h-5 w-5", config.text)} />
        </div>
      </div>
      <div className="mt-4">
        <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">{label}</p>
        <p className="text-2xl font-bold text-joveo-navy">{value}</p>
        {sublabel && <p className="text-xs text-muted-foreground mt-1">{sublabel}</p>}
      </div>
    </div>
  );
}
