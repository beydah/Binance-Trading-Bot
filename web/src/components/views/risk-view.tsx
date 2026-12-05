"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  Activity,
  Ban,
  CheckCircle2,
  Gauge,
  Globe2,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { QuantSwitch } from "@/components/ui/primitives";
import {
  ResponsiveTable,
  type ResponsiveTableColumn,
} from "@/components/ui/responsive-table";
import { resetCircuitBreakerRemote } from "@/lib/api-client";
import type { DashboardBundle, ExchangeMatrixRow } from "@/lib/types";
import { cn, formatCurrency } from "@/lib/utils";

export function RiskView({
  bundle,
  onToggleCircuitBreaker,
}: {
  bundle: DashboardBundle;
  onToggleCircuitBreaker: (tripped: boolean) => void;
}) {
  const [syncingReset, setSyncingReset] = React.useState(false);

  const risk = bundle.riskStatus;
  const isTripped = risk.circuit_breaker_tripped || risk.state !== "ACTIVE";
  const maxDd = Math.max(0.5, risk.max_daily_drawdown_pct);
  const drawdownRatio = Math.min(1, risk.drawdown_pct / maxDd);
  const gaugePct = Math.round(drawdownRatio * 100);

  const handleSwitchChange = async (nextTripped: boolean) => {
    onToggleCircuitBreaker(nextTripped);
    if (!nextTripped && bundle.mode === "live") {
      setSyncingReset(true);
      try {
        await resetCircuitBreakerRemote(risk.current_equity_usdt);
      } finally {
        setSyncingReset(false);
      }
    }
  };

  const exchangeColumns: ResponsiveTableColumn<ExchangeMatrixRow>[] = [
    {
      key: "exchange",
      header: "Exchange",
      isRowHeader: true,
      renderCell: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-semibold text-[#f1f5f9]">{row.exchange}</span>
          <span className="rounded border border-[#334155] bg-[#0c121f] px-1.5 py-0.5 font-mono-num text-[11px] text-[#94a3b8]">
            {row.ccxtId}
          </span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Spot Adapter",
      renderCell: (row) => (
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold",
            row.spotStatus === "CONNECTED"
              ? "border-[#34d399]/40 bg-[#34d399]/10 text-[#6ee7b7]"
              : "border-[#fbbf24]/40 bg-[#fbbf24]/10 text-[#fcd34d]"
          )}
        >
          <Activity className="h-3 w-3" aria-hidden="true" />
          {row.spotStatus}
        </span>
      ),
    },
    {
      key: "latency",
      header: "WS Latency",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#7dd3fc]">{row.wsLatencyMs} ms</span>
      ),
    },
    {
      key: "rateLimit",
      header: "Rate Budget",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">{row.rateLimitWeight}</span>
      ),
    },
    {
      key: "fees",
      header: "Maker / Taker",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">{row.makerTakerBps} bps</span>
      ),
    },
    {
      key: "oco",
      header: "Exit Protection",
      renderCell: (row) => (
        <span className="text-xs text-[#cbd5e1]">{row.ocoSupport}</span>
      ),
    },
    {
      key: "allocation",
      header: "Capital Share",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num font-semibold text-[#f1f5f9]">
          {row.allocationPct.toFixed(1)}%
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Top Grid: Drawdown Gauge & High-Water Mark + Circuit Breaker Switch */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Daily Max Drawdown Gauge & HWM Tracker */}
        <section className="quant-card p-5 lg:col-span-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Gauge className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-[#f1f5f9]">
                Daily Max Drawdown & High-Water Mark
              </h2>
            </div>
            <span className="font-mono-num text-xs text-[#94a3b8]">
              UTC Day: {risk.trading_day}
            </span>
          </div>

          {/* Gauge Bar */}
          <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-4 space-y-3">
            <div className="flex items-baseline justify-between gap-3">
              <div>
                <p className="text-xs text-[#94a3b8]">Current Intraday Drawdown</p>
                <div
                  className={cn(
                    "mt-1 font-mono-num text-3xl font-semibold",
                    isTripped
                      ? "text-[#fda4af]"
                      : risk.drawdown_pct >= maxDd * 0.7
                      ? "text-[#fcd34d]"
                      : "text-[#6ee7b7]"
                  )}
                >
                  <NumberFlow
                    value={risk.drawdown_pct}
                    suffix="%"
                    format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                  />
                </div>
              </div>
              <div className="text-right">
                <p className="text-xs text-[#94a3b8]">MAX_DAILY_DRAWDOWN_PCT</p>
                <p className="mt-1 font-mono-num text-lg font-semibold text-[#f1f5f9]">
                  {maxDd.toFixed(2)}%
                </p>
              </div>
            </div>

            <div
              className="h-3 w-full overflow-hidden rounded-full border border-[#334155] bg-[#101726]"
              role="progressbar"
              aria-valuenow={Math.min(100, gaugePct)}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Daily drawdown utilization against MAX_DAILY_DRAWDOWN_PCT"
            >
              <div
                className={cn(
                  "h-full transition-all duration-300",
                  isTripped
                    ? "bg-[#fb7185]"
                    : risk.drawdown_pct >= maxDd * 0.7
                    ? "bg-[#fbbf24]"
                    : "bg-[#34d399]"
                )}
                style={{ width: `${Math.max(4, gaugePct)}%` }}
              />
            </div>

            <div className="flex items-center justify-between font-mono-num text-xs text-[#94a3b8]">
              <span>0.00% Safe</span>
              <span>{gaugePct}% of limit consumed</span>
              <span>{maxDd.toFixed(2)}% Trip</span>
            </div>
          </div>

          {/* High-Water Mark Metrics */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-3">
              <p className="text-xs text-[#94a3b8]">High-Water Mark</p>
              <p className="mt-1 font-mono-num text-base font-semibold text-[#7dd3fc]">
                <NumberFlow
                  value={risk.peak_equity_usdt}
                  format={{ style: "currency", currency: "USD", maximumFractionDigits: 2 }}
                />
              </p>
            </div>
            <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-3">
              <p className="text-xs text-[#94a3b8]">Current Equity</p>
              <p className="mt-1 font-mono-num text-base font-semibold text-[#f1f5f9]">
                <NumberFlow
                  value={risk.current_equity_usdt}
                  format={{ style: "currency", currency: "USD", maximumFractionDigits: 2 }}
                />
              </p>
            </div>
            <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-3">
              <p className="text-xs text-[#94a3b8]">Open Slots / Max</p>
              <p className="mt-1 font-mono-num text-base font-semibold text-[#cbd5e1]">
                {risk.open_positions_count} / {risk.max_open_positions} (
                {risk.max_single_position_pct.toFixed(0)}% cap)
              </p>
            </div>
          </div>
        </section>

        {/* Interactive Circuit Breaker Control & Order Gating */}
        <section className="quant-card p-5 lg:col-span-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              {isTripped ? (
                <ShieldAlert className="h-4 w-4 text-[#fb7185]" aria-hidden="true" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-[#34d399]" aria-hidden="true" />
              )}
              <h2 className="text-base font-semibold text-[#f1f5f9]">
                Circuit Breaker & Pre-Trade Order Gate
              </h2>
            </div>

            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold",
                isTripped
                  ? "border-[#fb7185]/40 bg-[#fb7185]/10 text-[#fda4af]"
                  : "border-[#34d399]/40 bg-[#34d399]/10 text-[#6ee7b7]"
              )}
            >
              {isTripped ? (
                <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>{risk.state}</span>
            </span>
          </div>

          <div className="flex items-center justify-between gap-4 rounded-lg border border-[#1e293b] bg-[#0c121f] p-4">
            <div className="space-y-1">
              <label
                htmlFor="circuit-breaker-switch"
                className="text-sm font-semibold text-[#f1f5f9] cursor-pointer"
              >
                Simulate Circuit Breaker Trip
              </label>
              <p className="text-xs text-[#94a3b8]">
                {isTripped
                  ? risk.tripped_reason ||
                    "Circuit breaker active: automated BUY entries are blocked."
                  : "Toggle ON to simulate MAX_DAILY_DRAWDOWN_PCT breach and verify BUY gating."}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {syncingReset && (
                <span className="font-mono-num text-xs text-[#94a3b8]">Syncing...</span>
              )}
              <QuantSwitch
                id="circuit-breaker-switch"
                checked={isTripped}
                onCheckedChange={handleSwitchChange}
                dangerWhenChecked
                ariaLabel="Toggle circuit breaker simulation state"
              />
            </div>
          </div>

          {/* Live BUY vs Protective SELL Gate Verification */}
          <div className="space-y-2.5">
            <p className="text-xs font-semibold text-[#cbd5e1]">
              PortfolioRiskManager.evaluate_order() Policy Matrix
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs font-semibold text-[#f1f5f9]">
                    BUY BTCUSDT ({formatCurrency(1500, 0)})
                  </span>
                  {isTripped ? (
                    <span className="inline-flex items-center gap-1 rounded border border-[#fb7185]/40 bg-[#fb7185]/10 px-2 py-0.5 text-[11px] font-semibold text-[#fda4af]">
                      <Ban className="h-3 w-3" aria-hidden="true" />
                      BLOCKED
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded border border-[#34d399]/40 bg-[#34d399]/10 px-2 py-0.5 text-[11px] font-semibold text-[#6ee7b7]">
                      <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      ALLOWED
                    </span>
                  )}
                </div>
                <p className="text-xs text-[#94a3b8]">
                  {isTripped
                    ? "New long entries halted while state is CIRCUIT_BREAKER_TRIGGERED."
                    : "Within single-position cap and daily drawdown threshold."}
                </p>
              </div>

              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs font-semibold text-[#f1f5f9]">
                    SELL BTCUSDT (Protective Exit)
                  </span>
                  <span className="inline-flex items-center gap-1 rounded border border-[#34d399]/40 bg-[#34d399]/10 px-2 py-0.5 text-[11px] font-semibold text-[#6ee7b7]">
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    ALWAYS ALLOWED
                  </span>
                </div>
                <p className="text-xs text-[#94a3b8]">
                  Protective SELL, Stop-Loss, and OCO exits bypass circuit breaker locks.
                </p>
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* 5-Exchange CCXT Matrix */}
      <section className="quant-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Globe2 className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
            <div>
              <h2 className="text-base font-semibold text-[#f1f5f9]">
                5-Exchange CCXT Venue & Execution Matrix
              </h2>
              <p className="mt-0.5 text-xs text-[#94a3b8]">
                Normalized spot adapters, WebSocket latency, rate budgets, and OCO capability
                across Binance, Bybit, OKX, Kraken, and Coinbase
              </p>
            </div>
          </div>
          <span className="font-mono-num text-xs text-[#94a3b8]">
            {bundle.exchanges.length} configured CCXT venues
          </span>
        </div>

        <ResponsiveTable
          caption="Five-Exchange CCXT Spot Venue Matrix"
          captionId="ccxt-matrix-caption"
          columns={exchangeColumns}
          rows={bundle.exchanges}
          getRowKey={(row) => row.ccxtId}
        />
      </section>
    </div>
  );
}
