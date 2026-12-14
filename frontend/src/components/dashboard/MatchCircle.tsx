"use client";

import { cn } from "@/lib/utils";

interface MatchCircleProps {
  percentage: number;
  label?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

const SIZE_CONFIG: Record<string, { w: string; h: string; text: string; stroke: string }> = {
  sm: { w: "w-12", h: "h-12", text: "text-xs", stroke: "stroke-width-3" },
  md: { w: "w-16", h: "h-16", text: "text-sm", stroke: "stroke-width-4" },
  lg: { w: "w-20", h: "h-20", text: "text-base", stroke: "stroke-width-5" },
};

export function MatchCircle({
  percentage,
  label,
  size = "md",
  className,
}: MatchCircleProps) {
  const config = SIZE_CONFIG[size];
  const strokeDashoffset = 100 - percentage;
  const color = percentage >= 75 ? "text-joveo-green" : percentage >= 50 ? "text-joveo-gold" : "text-red-600";

  return (
    <div className={cn("relative flex items-center justify-center", className)}>
      <svg
        className={cn(
          "w-full h-full transform -rotate-90",
          config.w,
          config.h,
        )}
        viewBox="0 0 48 48"
      >
        <circle
          className="text-muted-foreground/20"
          cx="24"
          cy="24"
          r="20.5"
          fill="none"
          stroke="currentColor"
          strokeWidth={4}
        />
        <circle
          className={cn(
            "transition-all duration-700 ease-out",
            config.stroke,
            color,
          )}
          cx="24"
          cy="24"
          r="20.5"
          fill="none"
          stroke="currentColor"
          strokeDasharray="128.8"
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
        />
      </svg>
      <div className="absolute flex flex-col items-center justify-center">
        <span className={`font-bold ${config.text} text-joveo-navy`}>{percentage}%</span>
        {label && <span className="text-[10px] text-muted-foreground">{label}</span>}
      </div>
    </div>
  );
}
