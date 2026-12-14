"use client";

import { cn } from "@/lib/utils";

interface MetricCardProps {
  label: string;
  value: string | number;
  delta?: string;
}

export function MetricCard({ label, value, delta }: MetricCardProps) {
  return (
    <div className={cn(
      "rounded-xl border border-border bg-background p-5",
      "transition-all duration-200 hover:border-joveo-indigo/30"
    )}>
    <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">{label}</p>
    <div className="mt-2 flex items-baseline">
      <span className="text-2xl font-bold text-joveo-navy">{value}</span>
      {delta && <span className="ml-1 text-xs text-muted-foreground">{delta}</span>}
    </div>
  </div>
  );
}
