"use client";

import { Link } from "react-router-dom";

interface LogoProps {
  className?: string;
  compact?: boolean;
}

/**
 * Brand mark: a single indigo→navy tile with a clean monogram and a small teal
 * accent. Deliberately restrained — no decorative multi-colour glyph.
 */
export function Logo({ className, compact = false }: LogoProps) {
  return (
    <Link
      to="/"
      className={className}
      style={{ textDecoration: "none" }}
      aria-label="Talent Market Scout home"
    >
      <div className="flex items-center gap-2.5">
        <div className="relative flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-joveo-indigo to-joveo-navy">
          <span className="text-[13px] font-bold tracking-tight text-white">TM</span>
          <span className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-sidebar bg-joveo-teal" />
        </div>
        {!compact && (
          <div className="flex flex-col leading-tight">
            <span className="text-sm font-semibold tracking-tight text-sidebar-foreground">
              Talent Market Scout
            </span>
            <span className="text-[11px] text-sidebar-muted">Talent Market Intelligence</span>
          </div>
        )}
      </div>
    </Link>
  );
}
