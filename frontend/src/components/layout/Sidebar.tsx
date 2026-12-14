"use client";

import { useState, type ElementType } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  ChevronLeft,
  Compass,
  History as HistoryIcon,
  LayoutDashboard,
  PlusCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";
import { Button } from "@/components/ui/button";

interface NavItem {
  href: string;
  label: string;
  icon: ElementType;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/new-analysis", label: "New Analysis", icon: PlusCircle },
  { href: "/history", label: "Analysis History", icon: HistoryIcon },
  { href: "/about", label: "How it works", icon: Compass },
];

export function Sidebar() {
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside
      className={cn(
        "fixed left-0 top-0 z-50 flex h-screen flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-all duration-300",
        collapsed ? "w-20" : "w-72",
      )}
      aria-label="Main navigation"
    >
      <div className="flex h-full flex-col">
        {/* Brand */}
        <div
          className={cn(
            "flex items-center border-b border-sidebar-border px-4 py-5",
            collapsed ? "justify-center px-2" : "",
          )}
        >
          <Logo compact={collapsed} />
        </div>

        {/* Navigation */}
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = location.pathname === item.href;
            return (
              <Link
                key={item.href}
                to={item.href}
                title={collapsed ? item.label : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                  collapsed && "justify-center px-0",
                  isActive
                    ? "bg-sidebar-primary text-sidebar-primary-foreground"
                    : "text-sidebar-muted hover:bg-sidebar-accent hover:text-sidebar-foreground",
                )}
                aria-current={isActive ? "page" : undefined}
              >
                <Icon className="h-[18px] w-[18px] shrink-0" />
                {!collapsed && <span>{item.label}</span>}
              </Link>
            );
          })}
        </nav>

        {/* Quiet product note + collapse */}
        <div className="mt-auto border-t border-sidebar-border p-3">
          {!collapsed && (
            <p className="px-2 pb-3 text-[11px] leading-relaxed text-sidebar-muted">
              Evidence-backed market briefs for hiring teams. Every figure comes from real
              retrieved postings.
            </p>
          )}
          <button
            onClick={() => setCollapsed(!collapsed)}
            className={cn(
              "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-sidebar-muted transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground",
              collapsed && "justify-center px-0",
            )}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <ChevronLeft
              className={cn("h-4 w-4 transition-transform duration-200", collapsed && "rotate-180")}
            />
            {!collapsed && "Collapse"}
          </button>
        </div>
      </div>
    </aside>
  );
}

/**
 * Slim top bar. The product name lives in the sidebar, so this bar only carries
 * the live backend connection state and a quick-create action.
 */
export function TopBar({
  backendOnline,
  onRetry,
}: {
  backendOnline: boolean;
  onRetry?: () => void;
}) {
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur-md supports-[backdrop-filter]:bg-background/65">
      <div className="flex items-center justify-end gap-3 px-6 py-3">
        <div
          className={cn(
            "flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium",
            backendOnline
              ? "border-joveo-teal/25 bg-joveo-teal-soft text-joveo-teal"
              : "border-joveo-amber-border bg-joveo-amber-soft text-joveo-amber",
          )}
        >
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              backendOnline ? "bg-joveo-teal" : "bg-joveo-amber",
            )}
          />
          {backendOnline ? "Backend connected" : "Backend unavailable"}
        </div>
        {onRetry && !backendOnline && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        )}
      </div>
    </header>
  );
}
