"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  Activity,
  Ban,
  BarChart3,
  CheckCircle2,
  Gauge,
  Globe2,
  Lock,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { resetCircuitBreakerRemote } from "@/lib/api-client";
import type { DashboardBundle } from "@/lib/types";
import { cn, formatCurrency } from "@/lib/utils";

const SECURITY_BOUNDARIES = [
  {
    name: "X-API-Key /mcp Guard",
    detail: "Constant-time HMAC header validation on all MCP tool endpoints",
    status: "Enforced",
  },
  {
    name: "Symbol Path Sanitizer",
    detail: "Strict alphanumeric uppercase allowlist blocking path/query injection",
    status: "Enforced",
  },
  {
    name: "Decimal Lot Alignment",
    detail: "Exchange LOT_SIZE / TICK_SIZE quantization via Decimal ROUND_DOWN",
    status: "Verified",
  },
  {
    name: "Dependabot 0 Open Alerts",
    detail: "npm audit & Python dependency graph clear with 0 known CVEs",
    status: "0 Alerts",
  },
];

function formatPairLabel(symbol: string): string {
  if (symbol.endsWith("USDT") && symbol.length > 4) {
    return `${symbol.slice(0, -4)}/USDT`;
  }
  return symbol;
}

function getCorrelationCellTone(value: number, isDiagonal: boolean): string {
  if (isDiagonal) {
    return "bg-muted/60 text-foreground font-semibold";
  }
  if (value >= 0.75) {
    return "text-amber-600 dark:text-amber-400";
  }
  if (value <= 0.35) {
    return "text-emerald-600 dark:text-emerald-400";
  }
  return "text-foreground";
}

export function RiskView({
  bundle,
  onToggleCircuitBreaker,
}: {
  bundle: DashboardBundle;
  onToggleCircuitBreaker: (tripped: boolean) => void;
}) {
  const [syncingReset, setSyncingReset] = React.useState(false);

  const risk = bundle.riskStatus;
  const portfolioVar = bundle.portfolioVar;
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

  return (
    <div data-testid="view-risk" className="space-y-5">
      {/* Top 2-Column Grid: Drawdown Circuit Breaker Meter + Security Boundary Checklist */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Daily Drawdown Circuit Breaker Meter */}
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <div className="space-y-1">
              <CardTitle className="flex items-center gap-2">
                <Gauge className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                <span>Daily Drawdown Circuit Breaker</span>
              </CardTitle>
              <CardDescription>
                UTC Day {risk.trading_day} &middot; High-water mark protection &amp; pre-trade order gate
              </CardDescription>
            </div>
            <Badge variant={isTripped ? "destructive" : "success"}>
              {isTripped ? (
                <ShieldAlert className="h-3 w-3" aria-hidden="true" />
              ) : (
                <ShieldCheck className="h-3 w-3" aria-hidden="true" />
              )}
              <span>{risk.state}</span>
            </Badge>
          </CardHeader>

          <CardContent className="space-y-4">
            {/* Progress Meter */}
            <div className="space-y-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <div>
                  <p className="text-[11px] text-muted-foreground">
                    Current Intraday Drawdown
                  </p>
                  <p
                    className={cn(
                      "mt-0.5 font-mono-num text-2xl font-semibold",
                      isTripped
                        ? "text-rose-600 dark:text-rose-400"
                        : risk.drawdown_pct >= maxDd * 0.7
                        ? "text-amber-600 dark:text-amber-400"
                        : "text-emerald-600 dark:text-emerald-400"
                    )}
                  >
                    <NumberFlow
                      locales="en-US"
                      value={risk.drawdown_pct}
                      suffix="%"
                      format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                    />
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-[11px] text-muted-foreground">
                    MAX_DAILY_DRAWDOWN_PCT
                  </p>
                  <p className="mt-0.5 font-mono-num text-base font-semibold text-foreground">
                    {maxDd.toFixed(2)}%
                  </p>
                </div>
              </div>

              <div
                className="h-2.5 w-full overflow-hidden rounded-full bg-muted"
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
                      ? "bg-rose-500"
                      : risk.drawdown_pct >= maxDd * 0.7
                      ? "bg-amber-500"
                      : "bg-emerald-500"
                  )}
                  style={{ width: `${Math.max(4, gaugePct)}%` }}
                />
              </div>

              <div className="flex items-center justify-between font-mono-num text-[11px] text-muted-foreground">
                <span>0.00% Safe</span>
                <span>{gaugePct}% of limit consumed</span>
                <span>{maxDd.toFixed(2)}% Trip</span>
              </div>
            </div>

            <Separator />

            {/* High-Water Mark & Exposure Metrics (flat grid, NO nested cards) */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <p className="text-[11px] text-muted-foreground">High-Water Mark</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-foreground">
                  <NumberFlow
                    locales="en-US"
                    value={risk.peak_equity_usdt}
                    format={{
                      style: "currency",
                      currency: "USD",
                      maximumFractionDigits: 2,
                    }}
                  />
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Current Equity</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-foreground">
                  <NumberFlow
                    locales="en-US"
                    value={risk.current_equity_usdt}
                    format={{
                      style: "currency",
                      currency: "USD",
                      maximumFractionDigits: 2,
                    }}
                  />
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Open Slots / Max</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-foreground">
                  {risk.open_positions_count} / {risk.max_open_positions} (
                  {risk.max_single_position_pct.toFixed(0)}% cap)
                </p>
              </div>
            </div>

            <Separator />

            {/* Interactive Circuit Breaker Simulation Switch */}
            <div className="flex items-center justify-between gap-4">
              <div className="space-y-0.5">
                <label
                  htmlFor="circuit-breaker-switch"
                  className="text-xs font-semibold text-foreground cursor-pointer"
                >
                  Simulate Circuit Breaker Trip
                </label>
                <p className="text-xs text-muted-foreground">
                  {isTripped
                    ? risk.tripped_reason ||
                      "Circuit breaker active: automated BUY entries are blocked."
                    : "Toggle ON to simulate MAX_DAILY_DRAWDOWN_PCT breach and verify BUY gating."}
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {syncingReset && (
                  <span className="font-mono-num text-xs text-muted-foreground">
                    Syncing...
                  </span>
                )}
                <Switch
                  id="circuit-breaker-switch"
                  checked={isTripped}
                  onCheckedChange={handleSwitchChange}
                  dangerWhenChecked
                  ariaLabel="Toggle circuit breaker simulation state"
                />
              </div>
            </div>

            <Separator />

            {/* Pre-Trade Policy Gate Matrix (flat Separator rows) */}
            <div className="space-y-2.5">
              <p className="text-xs font-medium text-foreground">
                PortfolioRiskManager.evaluate_order() Policy Matrix
              </p>
              <div className="flex items-center justify-between gap-3 py-1">
                <div>
                  <p className="font-mono-num text-xs font-medium text-foreground">
                    BUY BTCUSDT ({formatCurrency(1500, 0)})
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    {isTripped
                      ? "New long entries halted while state is CIRCUIT_BREAKER_TRIGGERED."
                      : "Within single-position cap and daily drawdown threshold."}
                  </p>
                </div>
                {isTripped ? (
                  <Badge variant="destructive">
                    <Ban className="h-3 w-3" aria-hidden="true" />
                    BLOCKED
                  </Badge>
                ) : (
                  <Badge variant="success">
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    ALLOWED
                  </Badge>
                )}
              </div>
              <Separator />
              <div className="flex items-center justify-between gap-3 py-1">
                <div>
                  <p className="font-mono-num text-xs font-medium text-foreground">
                    SELL BTCUSDT (Protective Exit)
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Protective SELL, Stop-Loss, and OCO exits bypass circuit breaker locks.
                  </p>
                </div>
                <Badge variant="success">
                  <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                  ALWAYS ALLOWED
                </Badge>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Security Boundary Checklist */}
        <Card className="lg:col-span-5">
          <CardHeader className="flex flex-row items-center justify-between gap-2 space-y-0">
            <div className="space-y-1">
              <CardTitle className="flex items-center gap-2">
                <Lock className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                <span>Security Boundary</span>
              </CardTitle>
              <CardDescription>
                Runtime hardening &amp; static supply-chain posture
              </CardDescription>
            </div>
            <Badge variant="success">4 / 4 Clear</Badge>
          </CardHeader>

          <CardContent className="space-y-0">
            {SECURITY_BOUNDARIES.map((item, idx) => (
              <React.Fragment key={item.name}>
                {idx > 0 && <Separator />}
                <div className="flex items-start justify-between gap-3 py-3.5">
                  <div className="flex items-start gap-2.5 min-w-0">
                    <CheckCircle2
                      className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500"
                      aria-hidden="true"
                    />
                    <div className="min-w-0 space-y-0.5">
                      <p className="text-xs font-medium text-foreground">
                        {item.name}
                      </p>
                      <p className="text-[11px] leading-relaxed text-muted-foreground">
                        {item.detail}
                      </p>
                    </div>
                  </div>
                  <Badge variant="outline" className="shrink-0 font-mono-num">
                    {item.status}
                  </Badge>
                </div>
              </React.Fragment>
            ))}
          </CardContent>
        </Card>
      </div>

      {/* Multi-Asset Correlation & Value at Risk (VaR / CVaR) */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <span>Multi-Asset Correlation &amp; Value at Risk (VaR / CVaR)</span>
            </CardTitle>
            <CardDescription>
              {portfolioVar.horizon_days}-Day horizon &middot; {portfolioVar.lookback_bars}-bar log-return covariance ({portfolioVar.observations} observations)
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              variant={bundle.mode === "live" ? "success" : "outline"}
              className="font-mono-num"
            >
              {bundle.mode === "live" ? "Live /api/v1/risk/var" : "Snapshot Model"}
            </Badge>
            <Badge variant="outline" className="font-mono-num">
              Vol {portfolioVar.portfolio_volatility_pct.toFixed(2)}% / day
            </Badge>
            <Badge variant="success" className="font-mono-num">
              -{portfolioVar.diversification.diversification_benefit_pct.toFixed(1)}% Diversified
            </Badge>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {/* Horizontal Separator-Divided VaR / CVaR Metric Strip (NO nested cards) */}
          <div className="grid grid-cols-2 gap-4 lg:flex lg:items-stretch lg:gap-0">
            <div className="flex-1 lg:pr-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Parametric VaR (95%)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow
                  locales="en-US"
                  value={portfolioVar.parametric.var_95_pct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                {formatCurrency(portfolioVar.parametric.var_95_usdt, 0)} at risk
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Parametric CVaR (95%)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-amber-600 dark:text-amber-400">
                <NumberFlow
                  locales="en-US"
                  value={portfolioVar.parametric.cvar_95_pct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                ES {formatCurrency(portfolioVar.parametric.cvar_95_usdt, 0)}
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Parametric VaR (99%)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-rose-600 dark:text-rose-400">
                <NumberFlow
                  locales="en-US"
                  value={portfolioVar.parametric.var_99_pct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                CVaR {portfolioVar.parametric.cvar_99_pct.toFixed(2)}% ({formatCurrency(portfolioVar.parametric.var_99_usdt, 0)})
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Historical VaR (95%)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow
                  locales="en-US"
                  value={portfolioVar.historical.var_95_pct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                CVaR {portfolioVar.historical.cvar_95_pct.toFixed(2)}% ({formatCurrency(portfolioVar.historical.cvar_95_usdt, 0)})
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="col-span-2 flex-1 lg:pl-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Diversification Benefit (95%)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-emerald-600 dark:text-emerald-400">
                <NumberFlow
                  locales="en-US"
                  value={portfolioVar.diversification.diversification_benefit_pct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                {formatCurrency(portfolioVar.diversification.standalone_var_95_usdt, 0)} standalone &rarr;{" "}
                {formatCurrency(portfolioVar.diversification.diversified_var_95_usdt, 0)}
              </p>
            </div>
          </div>

          <Separator />

          {/* Pearson Correlation Matrix Table */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-foreground">
                Pearson Log-Return Correlation Matrix
              </p>
              <span className="font-mono-num text-[11px] text-muted-foreground">
                Portfolio Exposure {formatCurrency(portfolioVar.portfolio_value_usdt, 2)} &middot; Equal-Weighted Baseline
              </span>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-labelledby="correlation-matrix-caption"
              className="overflow-hidden rounded-md border border-border"
            >
              <Table>
                <caption id="correlation-matrix-caption" className="sr-only">
                  Multi-asset Pearson correlation matrix and standalone 1-day volatility
                </caption>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead scope="col">Asset</TableHead>
                    <TableHead scope="col" className="text-right">
                      Weight
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      1D Vol
                    </TableHead>
                    {portfolioVar.symbols.map((colSymbol) => (
                      <TableHead
                        key={colSymbol}
                        scope="col"
                        className="text-right font-mono-num"
                      >
                        {formatPairLabel(colSymbol)}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {portfolioVar.symbols.map((rowSymbol) => {
                    const weightPct = (portfolioVar.weights[rowSymbol] ?? 0) * 100;
                    const assetVol = portfolioVar.asset_volatilities_pct[rowSymbol] ?? 0;
                    return (
                      <TableRow key={rowSymbol}>
                        <th
                          scope="row"
                          className="px-3 py-2.5 text-left font-mono-num text-xs font-medium text-foreground whitespace-nowrap"
                        >
                          {formatPairLabel(rowSymbol)}
                        </th>
                        <TableCell className="text-right font-mono-num text-muted-foreground">
                          {weightPct.toFixed(1)}%
                        </TableCell>
                        <TableCell className="text-right font-mono-num text-muted-foreground">
                          {assetVol.toFixed(2)}%
                        </TableCell>
                        {portfolioVar.symbols.map((colSymbol) => {
                          const corr =
                            portfolioVar.correlation_matrix[rowSymbol]?.[colSymbol] ??
                            (rowSymbol === colSymbol ? 1.0 : 0.0);
                          const isDiag = rowSymbol === colSymbol;
                          return (
                            <TableCell
                              key={`${rowSymbol}-${colSymbol}`}
                              className={cn(
                                "text-right font-mono-num",
                                getCorrelationCellTone(corr, isDiag)
                              )}
                            >
                              {corr.toFixed(2)}
                            </TableCell>
                          );
                        })}
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 5-Exchange CCXT Table */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <Globe2 className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <span>5-Exchange CCXT Venue &amp; Execution Matrix</span>
            </CardTitle>
            <CardDescription>
              Normalized spot adapters, WebSocket latency, rate budgets, and OCO capability across Binance, Bybit, OKX, Kraken, and Coinbase
            </CardDescription>
          </div>
          <span className="font-mono-num text-xs text-muted-foreground">
            {bundle.exchanges.length} configured CCXT venues
          </span>
        </CardHeader>

        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Exchange</TableHead>
                <TableHead>Spot Adapter</TableHead>
                <TableHead className="text-right">WS Latency</TableHead>
                <TableHead className="text-right">Rate Budget</TableHead>
                <TableHead className="text-right">Maker / Taker</TableHead>
                <TableHead>Exit Protection</TableHead>
                <TableHead className="text-right">Capital Share</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {bundle.exchanges.map((row) => (
                <TableRow key={row.ccxtId}>
                  <TableCell className="font-medium text-foreground">
                    <div className="flex items-center gap-2">
                      <span>{row.exchange}</span>
                      <Badge variant="outline" className="font-mono-num">
                        {row.ccxtId}
                      </Badge>
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        row.spotStatus === "CONNECTED" ? "success" : "warning"
                      }
                    >
                      <Activity className="h-3 w-3" aria-hidden="true" />
                      {row.spotStatus}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-foreground">
                    {row.wsLatencyMs} ms
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {row.rateLimitWeight}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {row.makerTakerBps} bps
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {row.ocoSupport}
                  </TableCell>
                  <TableCell className="text-right font-mono-num font-semibold text-foreground">
                    {row.allocationPct.toFixed(1)}%
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
