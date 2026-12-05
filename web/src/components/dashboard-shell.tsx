"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import NumberFlow, { NumberFlowGroup } from "@number-flow/react";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import {
  BookOpen,
  Database,
  LayoutGrid,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Wifi,
  Zap,
} from "lucide-react";
import { Button, QuantTooltip } from "@/components/ui/primitives";
import { LedgerView } from "@/components/views/ledger-view";
import { OptimizerView } from "@/components/views/optimizer-view";
import { OverviewView } from "@/components/views/overview-view";
import { RiskView } from "@/components/views/risk-view";
import { loadDashboardBundle } from "@/lib/api-client";
import { createInitialDemoBundle, simulateLiveTick } from "@/lib/demo-data";
import type {
  DashboardBundle,
  DashboardTab,
  GeminiSignalAssessment,
} from "@/lib/types";
import { cn } from "@/lib/utils";

const VALID_TABS: readonly DashboardTab[] = ["overview", "optimizer", "ledger", "risk"];

function parseTabParam(raw: string | null): DashboardTab {
  if (raw && (VALID_TABS as readonly string[]).includes(raw)) {
    return raw as DashboardTab;
  }
  return "overview";
}

const TAB_ITEMS: Array<{
  id: DashboardTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "optimizer", label: "Walk-Forward Optimizer", icon: TrendingUp },
  { id: "ledger", label: "PnL & OCO Ledger", icon: BookOpen },
  { id: "risk", label: "Risk & CCXT Matrix", icon: ShieldAlert },
];

export function DashboardShell() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const initialTab = parseTabParam(searchParams.get("tab"));
  const [activeTab, setActiveTab] = React.useState<DashboardTab>(initialTab);
  const [bundle, setBundle] = React.useState<DashboardBundle>(() =>
    createInitialDemoBundle(
      process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
    )
  );
  const [tickCount, setTickCount] = React.useState(0);
  const [refreshing, setRefreshing] = React.useState(false);

  const tabRefs = React.useRef<Record<string, HTMLButtonElement | null>>({});

  React.useEffect(() => {
    const paramTab = parseTabParam(searchParams.get("tab"));
    setActiveTab(paramTab);
  }, [searchParams]);

  React.useEffect(() => {
    let active = true;
    loadDashboardBundle().then((loaded) => {
      if (active) setBundle(loaded);
    });
    return () => {
      active = false;
    };
  }, []);

  const handleTabChange = (next: string) => {
    const valid = parseTabParam(next);
    setActiveTab(valid);

    const el = tabRefs.current[valid];
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
    }

    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", valid);
    router.replace(`${pathname}?${params.toString()}`, { scroll: false });
  };

  const handleSimulateTick = () => {
    const nextTick = tickCount + 1;
    setTickCount(nextTick);
    setBundle((prev) => simulateLiveTick(prev, nextTick));
  };

  const handleRefreshApi = async () => {
    setRefreshing(true);
    try {
      const loaded = await loadDashboardBundle();
      setBundle(loaded);
    } finally {
      setRefreshing(false);
    }
  };

  const handleAssessmentUpdated = (
    symbol: string,
    assessment: GeminiSignalAssessment
  ) => {
    setBundle((prev) => ({
      ...prev,
      aiAssessments: {
        ...prev.aiAssessments,
        [symbol]: assessment,
      },
    }));
  };

  const handleToggleCircuitBreaker = (tripped: boolean) => {
    setBundle((prev) => {
      const peak = prev.riskStatus.peak_equity_usdt;
      const simulatedDrawdown = tripped
        ? Math.max(prev.riskStatus.max_daily_drawdown_pct + 0.45, prev.riskStatus.drawdown_pct)
        : 0.48;
      const simulatedEquity = tripped
        ? Number((peak * (1 - simulatedDrawdown / 100)).toFixed(2))
        : prev.kpis.equityUsdt;

      return {
        ...prev,
        riskStatus: {
          ...prev.riskStatus,
          state: tripped ? "CIRCUIT_BREAKER_TRIGGERED" : "ACTIVE",
          circuit_breaker_tripped: tripped,
          tripped_reason: tripped
            ? `Simulated drawdown ${simulatedDrawdown.toFixed(2)}% breached limit ${prev.riskStatus.max_daily_drawdown_pct.toFixed(2)}%`
            : null,
          drawdown_pct: Number(simulatedDrawdown.toFixed(2)),
          current_equity_usdt: simulatedEquity,
        },
      };
    });
  };

  return (
    <NumberFlowGroup>
      <div className="min-h-screen bg-[#090d16] text-[#f1f5f9]">
        <TabsPrimitive.Root value={activeTab} onValueChange={handleTabChange}>
          {/* Institutional Header */}
          <header className="border-b border-[#1e293b] bg-[#0c121f]">
            <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6 lg:px-8">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#334155] bg-[#101726] font-mono-num text-sm font-bold text-[#38bdf8]">
                    BT
                  </div>
                  <div>
                    <h1 className="text-lg font-bold tracking-tight text-[#f1f5f9] sm:text-xl">
                      Binance Spot Quant Desk
                    </h1>
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono-num text-xs text-[#94a3b8]">
                      <span>
                        BTC{" "}
                        <NumberFlow
                          value={bundle.kpis.btcPrice}
                          format={{ style: "currency", currency: "USD" }}
                          className="text-[#f1f5f9]"
                        />
                      </span>
                      <span>
                        ETH{" "}
                        <NumberFlow
                          value={bundle.kpis.ethPrice}
                          format={{ style: "currency", currency: "USD" }}
                          className="text-[#f1f5f9]"
                        />
                      </span>
                      <span>
                        SOL{" "}
                        <NumberFlow
                          value={bundle.kpis.solPrice}
                          format={{ style: "currency", currency: "USD" }}
                          className="text-[#f1f5f9]"
                        />
                      </span>
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  <QuantTooltip
                    content={
                      bundle.mode === "live"
                        ? `Connected to FastAPI control plane at ${bundle.apiBaseUrl}`
                        : `Backend offline at ${bundle.apiBaseUrl} — serving deterministic Keyless Demo snapshot`
                    }
                  >
                    <button
                      type="button"
                      onClick={handleRefreshApi}
                      className={cn(
                        "inline-flex h-9 items-center gap-2 rounded-full border px-3.5 text-xs font-semibold transition-colors cursor-pointer",
                        bundle.mode === "live"
                          ? "border-[#34d399]/50 bg-[#34d399]/10 text-[#6ee7b7] hover:bg-[#34d399]/20"
                          : "border-[#38bdf8]/40 bg-[#38bdf8]/10 text-[#7dd3fc] hover:bg-[#38bdf8]/20"
                      )}
                    >
                      {bundle.mode === "live" ? (
                        <Wifi className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <Database className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      <span>
                        {bundle.mode === "live" ? "Live API" : "Keyless Demo"}
                      </span>
                      <RefreshCw
                        className={cn("h-3 w-3 opacity-80", refreshing && "animate-spin")}
                        aria-hidden="true"
                      />
                    </button>
                  </QuantTooltip>

                  <Button variant="primary" size="md" onClick={handleSimulateTick}>
                    <Zap className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Simulate Live Tick</span>
                  </Button>
                </div>
              </div>
            </div>

            {/* Single-row horizontal-scroll Radix Tabs with 3px bottom underline */}
            <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
              <TabsPrimitive.List
                aria-label="Quant Desk Views"
                className="quant-tablist"
              >
                {TAB_ITEMS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <TabsPrimitive.Trigger
                      key={item.id}
                      value={item.id}
                      ref={(node) => {
                        tabRefs.current[item.id] = node;
                      }}
                      className="quant-tab-trigger"
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{item.label}</span>
                    </TabsPrimitive.Trigger>
                  );
                })}
              </TabsPrimitive.List>
            </div>
          </header>

          <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
            <TabsPrimitive.Content value="overview" className="outline-none">
              <OverviewView
                bundle={bundle}
                onAssessmentUpdated={handleAssessmentUpdated}
              />
            </TabsPrimitive.Content>

            <TabsPrimitive.Content value="optimizer" className="outline-none">
              <OptimizerView initialSummary={bundle.walkForward} />
            </TabsPrimitive.Content>

            <TabsPrimitive.Content value="ledger" className="outline-none">
              <LedgerView bundle={bundle} />
            </TabsPrimitive.Content>

            <TabsPrimitive.Content value="risk" className="outline-none">
              <RiskView
                bundle={bundle}
                onToggleCircuitBreaker={handleToggleCircuitBreaker}
              />
            </TabsPrimitive.Content>
          </main>
        </TabsPrimitive.Root>
      </div>
    </NumberFlowGroup>
  );
}
