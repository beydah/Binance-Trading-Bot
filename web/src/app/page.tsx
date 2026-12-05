import { Suspense } from "react";
import { DashboardShell } from "@/components/dashboard-shell";

function DashboardFallback() {
  return (
    <div className="min-h-screen bg-[#090d16] px-6 py-8 text-[#94a3b8]">
      <div className="mx-auto max-w-7xl rounded-xl border border-[#1e293b] bg-[#101726] p-6 text-sm">
        Initializing Binance Spot Quant Desk...
      </div>
    </div>
  );
}

export default function HomePage() {
  return (
    <Suspense fallback={<DashboardFallback />}>
      <DashboardShell />
    </Suspense>
  );
}
