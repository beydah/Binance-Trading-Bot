"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import NumberFlow, { NumberFlowGroup } from "@number-flow/react";
import {
  ChevronRight,
  Moon,
  PanelLeft,
  RefreshCw,
  Sun,
  Zap,
} from "lucide-react";
import { AppSidebar, SIDEBAR_NAV_ITEMS } from "@/components/app-sidebar";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { TooltipHint } from "@/components/ui/tooltip";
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

const SYMBOL_SEGMENTS = [
  { symbol: "BTCUSDT", label: "BTC/USDT" },
  { symbol: "ETHUSDT", label: "ETH/USDT" },
  { symbol: "SOLUSDT", label: "SOL/USDT" },
] as const;

function parseTabParam(raw: string | null): DashboardTab {
  if (raw && (VALID_TABS as readonly string[]).includes(raw)) {
    return raw as DashboardTab;
  }
  return "overview";
}

export function DashboardShell() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const initialTab = parseTabParam(searchParams.get("tab"));
  const [activeTab, setActiveTab] = React.useState<DashboardTab>(initialTab);
  const [selectedSymbol, setSelectedSymbol] = React.useState<string>("BTCUSDT");
  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = React.useState(false);
  const [theme, setTheme] = React.useState<"dark" | "light">("dark");

  const [bundle, setBundle] = React.useState<DashboardBundle>(() =>
    createInitialDemoBundle(
      process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
    )
  );
  const [tickCount, setTickCount] = React.useState(0);
  const [refreshing, setRefreshing] = React.useState(false);

  React.useEffect(() => {
    const paramTab = parseTabParam(searchParams.get("tab"));
    setActiveTab(paramTab);
  }, [searchParams]);

  React.useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [theme]);

  React.useEffect(() => {
    let active = true;
    loadDashboardBundle().then((loaded) => {
      if (active) setBundle(loaded);
    });
    return () => {
      active = false;
    };
  }, []);

  const handleSelectTab = (tab: DashboardTab) => {
    setActiveTab(tab);
    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", tab);
    router.replace(`${pathname}?${params.toString()}`, { scroll: false });
  };

  const handleSidebarTrigger = () => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setMobileSidebarOpen((prev) => !prev);
    } else {
      setSidebarCollapsed((prev) => !prev);
    }
  };

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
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
        ? Math.max(
            prev.riskStatus.max_daily_drawdown_pct + 0.45,
            prev.riskStatus.drawdown_pct
          )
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

  const activeNavItem =
    SIDEBAR_NAV_ITEMS.find((item) => item.id === activeTab) ??
    SIDEBAR_NAV_ITEMS[0];

  const activeMarkPrice = React.useMemo(() => {
    if (selectedSymbol === "ETHUSDT") return bundle.kpis.ethPrice;
    if (selectedSymbol === "SOLUSDT") return bundle.kpis.solPrice;
    const match = bundle.goldenFiveMatrix.find((r) => r.symbol === selectedSymbol);
    return match ? match.price : bundle.kpis.btcPrice;
  }, [bundle.goldenFiveMatrix, bundle.kpis, selectedSymbol]);

  const activeSymbolDisplay =
    SYMBOL_SEGMENTS.find((s) => s.symbol === selectedSymbol)?.label ??
    selectedSymbol.replace("USDT", "/USDT");

  const realized30dPnl = React.useMemo(() => {
    const base = bundle.dailyPnlBars.reduce((sum, b) => sum + b.netPnlUsdt, 0);
    const liveShift = bundle.kpis.dailyPnlUsdt - 412.9;
    return Number((base + liveShift).toFixed(2));
  }, [bundle.dailyPnlBars, bundle.kpis.dailyPnlUsdt]);

  const p95OrderLatencyMs = React.useMemo(() => {
    const latencies = bundle.exchanges
      .map((ex) => ex.wsLatencyMs)
      .sort((a, b) => a - b);
    return latencies[latencies.length - 1] ?? 49;
  }, [bundle.exchanges]);

  return (
    <NumberFlowGroup>
      <div className="flex min-h-screen bg-background text-foreground">
        <AppSidebar
          activeTab={activeTab}
          onSelectTab={handleSelectTab}
          collapsed={sidebarCollapsed}
          mobileOpen={mobileSidebarOpen}
          onCloseMobile={() => setMobileSidebarOpen(false)}
          mode={bundle.mode}
          circuitBreakerTripped={bundle.riskStatus.circuit_breaker_tripped}
        />

        <div className="flex min-w-0 flex-1 flex-col">
          {/* Slim h-12 Top Header */}
          <header className="sticky top-0 z-30 flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border bg-background/95 px-4 backdrop-blur-xs">
            <div className="flex min-w-0 items-center gap-2.5">
              <Button
                variant="ghost"
                size="icon"
                onClick={handleSidebarTrigger}
                aria-label="Toggle sidebar"
              >
                <PanelLeft className="h-4 w-4" aria-hidden="true" />
              </Button>

              <Separator orientation="vertical" className="h-4" />

              <nav
                aria-label="Breadcrumb"
                className="flex min-w-0 items-center gap-1.5 text-xs"
              >
                <span className="hidden sm:inline text-muted-foreground">
                  Control Plane
                </span>
                <ChevronRight
                  className="hidden sm:inline h-3.5 w-3.5 text-muted-foreground"
                  aria-hidden="true"
                />
                <span className="truncate font-medium text-foreground">
                  {activeNavItem.label}
                </span>
              </nav>
            </div>

            <div className="flex items-center gap-2">
              {/* Symbol Segmented Control */}
              <div
                className="hidden sm:inline-flex items-center rounded-md border border-border bg-muted p-0.5"
                role="group"
                aria-label="Active trading symbol"
              >
                {SYMBOL_SEGMENTS.map((seg) => (
                  <button
                    key={seg.symbol}
                    type="button"
                    onClick={() => setSelectedSymbol(seg.symbol)}
                    className={cn(
                      "rounded-sm px-2.5 py-1 font-mono-num text-[11px] font-medium transition-colors cursor-pointer",
                      selectedSymbol === seg.symbol
                        ? "bg-background text-foreground shadow-xs"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {seg.label}
                  </button>
                ))}
              </div>

              <TooltipHint
                content={
                  bundle.mode === "live"
                    ? `Connected to FastAPI at ${bundle.apiBaseUrl}`
                    : `Offline snapshot (${bundle.apiBaseUrl}) — click to retry`
                }
              >
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleRefreshApi}
                  className="hidden lg:inline-flex font-mono-num"
                >
                  <RefreshCw
                    className={cn("h-3 w-3", refreshing && "animate-spin")}
                    aria-hidden="true"
                  />
                  <span>{bundle.mode === "live" ? "Live API" : "Demo"}</span>
                </Button>
              </TooltipHint>

              <Button
                variant="default"
                size="sm"
                data-testid="btn-simulate-tick"
                onClick={handleSimulateTick}
              >
                <Zap className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Simulate Tick</span>
              </Button>

              <Button
                variant="outline"
                size="sm"
                data-testid="btn-theme-toggle"
                onClick={handleToggleTheme}
                aria-label={
                  theme === "dark" ? "Switch to Light theme" : "Switch to Dark theme"
                }
              >
                {theme === "dark" ? (
                  <>
                    <Sun className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="hidden md:inline">Light</span>
                  </>
                ) : (
                  <>
                    <Moon className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="hidden md:inline">Dark</span>
                  </>
                )}
              </Button>
            </div>
          </header>

          {/* Main Workspace */}
          <main className="mx-auto w-full max-w-7xl flex-1 space-y-5 px-4 py-5 sm:px-6">
            {/* Single Horizontal Metric Strip with vertical 1px Separator dividers */}
            <section
              aria-label="Portfolio telemetry strip"
              className="rounded-lg border border-border bg-card px-5 py-4"
            >
              <div className="grid grid-cols-2 gap-4 lg:flex lg:items-stretch lg:gap-0">
                <div className="flex-1 lg:pr-5">
                  <p className="text-[11px] font-medium text-muted-foreground">
                    Portfolio Equity
                  </p>
                  <div className="mt-1 font-mono tabular-nums font-mono-num text-xl font-semibold text-foreground">
                    <NumberFlow
                      locales="en-US"
                      value={bundle.kpis.equityUsdt}
                      format={{
                        style: "currency",
                        currency: "USD",
                        maximumFractionDigits: 2,
                      }}
                    />
                  </div>
                  <p className="mt-0.5 font-mono tabular-nums font-mono-num text-[11px] text-emerald-600 dark:text-emerald-400">
                    <NumberFlow
                      locales="en-US"
                      value={bundle.kpis.roiPct}
                      suffix="% ROI"
                      format={{ signDisplay: "always", maximumFractionDigits: 2 }}
                    />
                  </p>
                </div>

                <Separator orientation="vertical" className="hidden h-auto lg:block" />

                <div className="flex-1 lg:px-5">
                  <p className="text-[11px] font-medium text-muted-foreground">
                    Realized 30d PnL
                  </p>
                  <div
                    className={cn(
                      "mt-1 font-mono tabular-nums font-mono-num text-xl font-semibold",
                      realized30dPnl >= 0
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-rose-600 dark:text-rose-400"
                    )}
                  >
                    <NumberFlow
                      locales="en-US"
                      value={realized30dPnl}
                      format={{
                        style: "currency",
                        currency: "USD",
                        signDisplay: "always",
                        maximumFractionDigits: 2,
                      }}
                    />
                  </div>
                  <p className="mt-0.5 font-mono tabular-nums font-mono-num text-[11px] text-muted-foreground">
                    Win Rate{" "}
                    <NumberFlow
                      locales="en-US"
                      value={bundle.kpis.winRatePct}
                      suffix="%"
                      format={{ maximumFractionDigits: 1 }}
                    />
                  </p>
                </div>

                <Separator orientation="vertical" className="hidden h-auto lg:block" />

                <div className="flex-1 lg:px-5">
                  <p className="text-[11px] font-medium text-muted-foreground">
                    Spot Mark Price ({activeSymbolDisplay})
                  </p>
                  <div className="mt-1 font-mono tabular-nums font-mono-num text-xl font-semibold text-foreground">
                    <NumberFlow
                      locales="en-US"
                      value={activeMarkPrice}
                      format={{
                        style: "currency",
                        currency: "USD",
                        maximumFractionDigits: 2,
                      }}
                    />
                  </div>
                  <p className="mt-0.5 font-mono tabular-nums font-mono-num text-[11px] text-muted-foreground">
                    Sharpe{" "}
                    <NumberFlow
                      locales="en-US"
                      value={bundle.kpis.sharpeRatio}
                      format={{
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      }}
                    />
                  </p>
                </div>

                <Separator orientation="vertical" className="hidden h-auto lg:block" />

                <div className="flex-1 lg:px-5">
                  <p className="text-[11px] font-medium text-muted-foreground">
                    Daily Drawdown
                  </p>
                  <div
                    className={cn(
                      "mt-1 font-mono tabular-nums font-mono-num text-xl font-semibold",
                      bundle.riskStatus.circuit_breaker_tripped
                        ? "text-rose-600 dark:text-rose-400"
                        : bundle.riskStatus.drawdown_pct >=
                          bundle.riskStatus.max_daily_drawdown_pct * 0.7
                        ? "text-amber-600 dark:text-amber-400"
                        : "text-emerald-600 dark:text-emerald-400"
                    )}
                  >
                    <NumberFlow
                      locales="en-US"
                      value={bundle.riskStatus.drawdown_pct}
                      suffix="%"
                      format={{
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      }}
                    />
                  </div>
                  <p className="mt-0.5 font-mono tabular-nums font-mono-num text-[11px] text-muted-foreground">
                    Limit {bundle.riskStatus.max_daily_drawdown_pct.toFixed(1)}%
                  </p>
                </div>

                <Separator orientation="vertical" className="hidden h-auto lg:block" />

                <div className="flex-1 lg:pl-5">
                  <p className="text-[11px] font-medium text-muted-foreground">
                    P95 Order Latency
                  </p>
                  <div className="mt-1 font-mono tabular-nums font-mono-num text-xl font-semibold text-foreground">
                    <NumberFlow
                      locales="en-US"
                      value={p95OrderLatencyMs}
                      suffix=" ms"
                    />
                  </div>
                  <p className="mt-0.5 font-mono tabular-nums font-mono-num text-[11px] text-muted-foreground">
                    {bundle.activeOcoOrders.length} active OCO
                  </p>
                </div>
              </div>
            </section>

            {/* Active View */}
            {activeTab === "overview" && (
              <OverviewView
                bundle={bundle}
                selectedSymbol={selectedSymbol}
                onSelectSymbol={setSelectedSymbol}
                tickCount={tickCount}
                p95LatencyMs={p95OrderLatencyMs}
                onAssessmentUpdated={handleAssessmentUpdated}
              />
            )}

            {activeTab === "optimizer" && (
              <OptimizerView
                initialSummary={bundle.walkForward}
                selectedSymbol={selectedSymbol}
              />
            )}

            {activeTab === "ledger" && <LedgerView bundle={bundle} />}

            {activeTab === "risk" && (
              <RiskView
                bundle={bundle}
                onToggleCircuitBreaker={handleToggleCircuitBreaker}
              />
            )}
          </main>
        </div>
      </div>
    </NumberFlowGroup>
  );
}
