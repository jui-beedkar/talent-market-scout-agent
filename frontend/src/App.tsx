"use client";

import { cn } from "@/lib/utils";
import { useEffect, useState } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import Overview from "@/pages/Overview";
import NewAnalysis from "@/pages/NewAnalysis";
import MarketReport from "@/pages/MarketReport";
import JobEvidence from "@/pages/JobEvidence";
import History from "@/pages/History";
import About from "@/pages/About";
import { Sidebar, TopBar } from "@/components/layout/Sidebar";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== "undefined" ? window.location.origin : "") ||
  "http://localhost:8000";

export default function App() {
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function checkHealth() {
      try {
        const res = await fetch(`${API_BASE_URL}/api/health`, {
          method: "GET",
          headers: { "Content-Type": "application/json" },
        });
        if (!cancelled) setBackendOnline(res.ok);
      } catch {
        if (!cancelled) setBackendOnline(false);
      }
    }
    checkHealth();
    const interval = setInterval(checkHealth, 15000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [API_BASE_URL]);

  return (
    <BrowserRouter>
      <Toaster position="bottom-right" richColors />
      <div className="flex h-screen bg-background">
        <Sidebar />
        <div
          className={cn(
            "flex-1 flex flex-col overflow-hidden",
            "lg:pl-72", // Offset for expanded sidebar width (w-72 = 18rem)
          )}
        >
          <TopBar backendOnline={backendOnline ?? true} />
          <main className="flex-1 overflow-y-auto bg-background p-6 lg:p-8">
            <div className="mx-auto w-full max-w-6xl">
              <Routes>
                <Route path="/" element={<Overview />} />
                <Route path="/new-analysis" element={<NewAnalysis />} />
                <Route path="/report/:runId" element={<MarketReport />} />
                <Route path="/evidence/:runId" element={<JobEvidence />} />
                <Route path="/history" element={<History />} />
                <Route path="/about" element={<About />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </div>
          </main>
        </div>
      </div>
    </BrowserRouter>
  );
}
