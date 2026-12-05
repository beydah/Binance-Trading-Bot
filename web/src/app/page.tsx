import { Suspense } from "react";
import { DashboardShell } from "@/components/dashboard-shell";

function DashboardFallback() {
  return (
    <div className="min-h-screen bg-background px-6 py-8 text-muted-foreground">
      <div className="mx-auto max-w-7xl rounded-lg border border-border bg-card p-6 text-sm text-card-foreground">
        Initializing Binance Bot · Spot v2.4 Control Plane...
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
