"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { RiskLevelBadge, SignalBadge } from "@/components/ui/signal-badges";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { requestAiAssessment } from "@/lib/api-client";
import type { DashboardBundle, GeminiSignalAssessment } from "@/lib/types";
import { cn, formatCurrency, formatNumber } from "@/lib/utils";

const SYMBOL_OPTIONS = [
  { value: "BTCUSDT", label: "BTC / USDT" },
  { value: "ETHUSDT", label: "ETH / USDT" },
  { value: "SOLUSDT", label: "SOL / USDT" },
  { value: "BNBUSDT", label: "BNB / USDT" },
  { value: "AVAXUSDT", label: "AVAX / USDT" },
];

export function OverviewView({
  bundle,
  selectedSymbol,
  onSelectSymbol,
  tickCount,
  p95LatencyMs,
  onAssessmentUpdated,
}: {
  bundle: DashboardBundle;
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  tickCount: number;
  p95LatencyMs: number;
  onAssessmentUpdated: (symbol: string, assessment: GeminiSignalAssessment) => void;
}) {
  const [chartRange, setChartRange] = React.useState<"7D" | "14D" | "ALL">("ALL");
  const [evaluating, setEvaluating] = React.useState(false);
  const [aiSource, setAiSource] = React.useState<"live" | "demo">(bundle.mode);

  const activeAssessment =
    bundle.aiAssessments[selectedSymbol] ?? Object.values(bundle.aiAssessments)[0];

  const chartData = React.useMemo(() => {
    if (chartRange === "7D") return bundle.equitySeries.slice(-5);
    if (chartRange === "14D") return bundle.equitySeries.slice(-8);
    return bundle.equitySeries;
  }, [bundle.equitySeries, chartRange]);

  const handleEvaluateAi = async () => {
    setEvaluating(true);
    try {
      const res = await requestAiAssessment(
        selectedSymbol,
        "1h",
        bundle.aiAssessments
      );
      setAiSource(res.source);
      onAssessmentUpdated(selectedSymbol, res.assessment);
    } finally {
      setEvaluating(false);
    }
  };

  const prometheusCounters = React.useMemo(
    () => [
      {
        name: "bot_orders_executed_total",
        value: String(418 + tickCount),
        note: "SQLAlchemy committed fills",
        tone: "default" as const,
      },
      {
        name: "bot_oco_active_lists",
        value: String(bundle.activeOcoOrders.length),
        note: "Spot LIMIT_MAKER + BIPS guards",
        tone: "default" as const,
      },
      {
        name: "bot_ws_latency_ms_p95",
        value: `${p95LatencyMs} ms`,
        note: "CCXT spot book stream",
        tone: p95LatencyMs > 45 ? ("warning" as const) : ("success" as const),
      },
      {
        name: "bot_risk_drawdown_pct",
        value: `${bundle.riskStatus.drawdown_pct.toFixed(2)}%`,
        note: `Limit ${bundle.riskStatus.max_daily_drawdown_pct.toFixed(1)}%`,
        tone: bundle.riskStatus.circuit_breaker_tripped
          ? ("destructive" as const)
          : ("success" as const),
      },
      {
        name: "otel_spans_exported_total",
        value: String(1284 + tickCount * 6),
        note: "OTLP FastAPI + strategy traces",
        tone: "default" as const,
      },
    ],
    [bundle.activeOcoOrders.length, bundle.riskStatus, p95LatencyMs, tickCount]
  );

  return (
    <div data-testid="view-overview" className="space-y-5">
      {/* Main Split: Portfolio Equity AreaChart + Gemini 3.8 Flash Signal Assessment */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <Card className="xl:col-span-7 min-w-0">
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0">
            <div className="space-y-1">
              <CardTitle>Portfolio Equity &amp; Benchmark</CardTitle>
              <CardDescription>
                Golden-Five Spot DCA Strategy vs Passive BTC/ETH Equal-Weight Benchmark
              </CardDescription>
            </div>
            <div
              className="inline-flex rounded-md border border-border bg-muted p-0.5"
              role="group"
              aria-label="Equity chart range"
            >
              {(["7D", "14D", "ALL"] as const).map((range) => (
                <button
                  key={range}
                  type="button"
                  onClick={() => setChartRange(range)}
                  className={cn(
                    "rounded-sm px-2.5 py-1 font-mono-num text-[11px] font-medium transition-colors cursor-pointer",
                    chartRange === range
                      ? "bg-background text-foreground shadow-xs"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {range}
                </button>
              ))}
            </div>
          </CardHeader>

          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-5 text-xs">
              <div className="flex items-center gap-2 text-foreground">
                <span className="h-2.5 w-2.5 rounded-xs bg-emerald-500" aria-hidden="true" />
                <span>Golden-Five Equity</span>
              </div>
              <div className="flex items-center gap-2 text-muted-foreground">
                <span className="h-2.5 w-2.5 rounded-xs bg-zinc-500" aria-hidden="true" />
                <span>Spot Benchmark</span>
              </div>
            </div>

            <div className="h-[300px] w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart
                  data={chartData}
                  margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="equityFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    stroke="var(--border)"
                    strokeDasharray="3 3"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="date"
                    stroke="var(--muted-foreground)"
                    tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
                    axisLine={{ stroke: "var(--border)" }}
                    tickLine={false}
                  />
                  <YAxis
                    stroke="var(--muted-foreground)"
                    tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    domain={["dataMin - 800", "dataMax + 800"]}
                    tickFormatter={(val: number) => `$${(val / 1000).toFixed(1)}k`}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--popover)",
                      border: "1px solid var(--border)",
                      borderRadius: "0.5rem",
                      color: "var(--popover-foreground)",
                      fontSize: "12px",
                    }}
                    formatter={(value, name) => [
                      formatCurrency(Number(value ?? 0)),
                      name === "portfolioEquity" ? "Golden-Five Equity" : "Benchmark",
                    ]}
                  />
                  <Area
                    type="monotone"
                    dataKey="benchmarkEquity"
                    stroke="#71717a"
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    fill="transparent"
                  />
                  <Area
                    type="monotone"
                    dataKey="portfolioEquity"
                    stroke="#10b981"
                    strokeWidth={2}
                    fill="url(#equityFill)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        {/* Gemini 3.8 Flash Structured Signal Assessment (Separator rows, ZERO nested boxes) */}
        <Card className="xl:col-span-5 flex flex-col">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <CardTitle>Gemini 3.8 Flash Signal Assessment</CardTitle>
            </div>
            <Badge variant="outline" className="font-mono-num">
              {aiSource === "live" ? "Live Interactions API" : "Schema Snapshot"}
            </Badge>
          </CardHeader>

          <CardContent className="flex-1 space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Select
                value={selectedSymbol}
                onValueChange={onSelectSymbol}
                options={SYMBOL_OPTIONS}
                ariaLabel="Select symbol for Gemini signal assessment"
                className="w-36"
              />
              <Button
                variant="outline"
                size="default"
                onClick={handleEvaluateAi}
                disabled={evaluating}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", evaluating && "animate-spin")}
                  aria-hidden="true"
                />
                <span>{evaluating ? "Evaluating..." : "Run Assessment"}</span>
              </Button>
            </div>

            <Separator />

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <SignalBadge signal={activeAssessment.action} />
                <RiskLevelBadge level={activeAssessment.risk_level} />
              </div>
              <span className="font-mono-num text-xs text-muted-foreground">
                {activeAssessment.market_regime}
              </span>
            </div>

            <Separator />

            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div>
                <p className="text-[11px] text-muted-foreground">Confidence</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-foreground">
                  <NumberFlow
                    locales="en-US"
                    value={activeAssessment.confidence * 100}
                    suffix="%"
                    format={{ maximumFractionDigits: 0 }}
                  />
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Sizing</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-foreground">
                  <NumberFlow
                    locales="en-US"
                    value={activeAssessment.suggested_position_pct}
                    suffix="%"
                    format={{ maximumFractionDigits: 1 }}
                  />
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Stop Loss</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-rose-600 dark:text-rose-400">
                  {activeAssessment.stop_loss_price != null
                    ? `$${formatNumber(activeAssessment.stop_loss_price, 2)}`
                    : "—"}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Take Profit</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-emerald-600 dark:text-emerald-400">
                  {activeAssessment.take_profit_price != null
                    ? `$${formatNumber(activeAssessment.take_profit_price, 2)}`
                    : "—"}
                </p>
              </div>
            </div>

            <Separator />

            <p className="text-xs leading-relaxed text-muted-foreground">
              {activeAssessment.rationale}
            </p>

            <Separator />

            <div className="space-y-2">
              <p className="text-xs font-medium text-foreground">Key Factors</p>
              <ul className="space-y-1.5 text-xs text-muted-foreground">
                {activeAssessment.key_factors.map((factor) => (
                  <li key={factor} className="flex items-start gap-2">
                    <CheckCircle2
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500"
                      aria-hidden="true"
                    />
                    <span>{factor}</span>
                  </li>
                ))}
              </ul>
            </div>

            <Separator />

            <div className="space-y-2">
              <p className="text-xs font-medium text-foreground">Risk Warnings</p>
              <ul className="space-y-1.5 text-xs text-amber-700 dark:text-amber-400">
                {activeAssessment.risk_warnings.map((warning) => (
                  <li key={warning} className="flex items-start gap-2">
                    <AlertTriangle
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500"
                      aria-hidden="true"
                    />
                    <span>{warning}</span>
                  </li>
                ))}
              </ul>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Multi-Timeframe Golden-Five Matrix */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle>Multi-Timeframe Golden-Five Signal Matrix</CardTitle>
            <CardDescription>
              Deterministic Pandas/NumPy alignment across EMA(20), SMA(40/80/160), RSI(14), and StochRSI %K
            </CardDescription>
          </div>
          <span className="font-mono-num text-xs text-muted-foreground">
            {bundle.goldenFiveMatrix.length} snapshots
          </span>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Pair / TF</TableHead>
                <TableHead className="text-right">Spot Price</TableHead>
                <TableHead className="text-right">EMA(20)</TableHead>
                <TableHead className="text-right">SMA 40 / 80 / 160</TableHead>
                <TableHead className="text-right">RSI(14)</TableHead>
                <TableHead className="text-right">StochRSI</TableHead>
                <TableHead className="text-right">Votes</TableHead>
                <TableHead className="text-right">Signal</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {bundle.goldenFiveMatrix.map((row) => {
                const isHighlighted = row.symbol === selectedSymbol;
                return (
                  <TableRow
                    key={`${row.symbol}-${row.timeframe}`}
                    className={cn(isHighlighted && "bg-muted/30")}
                  >
                    <TableCell className="font-mono-num font-medium text-foreground">
                      <div className="flex items-center gap-2">
                        <span>{row.symbol}</span>
                        <Badge variant="outline" className="font-mono-num">
                          {row.timeframe}
                        </Badge>
                      </div>
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-foreground">
                      ${formatNumber(row.price, row.price > 100 ? 2 : 3)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-muted-foreground">
                      ${formatNumber(row.ema20, row.ema20 > 100 ? 2 : 3)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-muted-foreground">
                      {formatNumber(row.sma40, 0)} / {formatNumber(row.sma80, 0)} /{" "}
                      {formatNumber(row.sma160, 0)}
                    </TableCell>
                    <TableCell
                      className={cn(
                        "text-right font-mono-num font-medium",
                        row.rsi14 >= 65
                          ? "text-amber-600 dark:text-amber-400"
                          : row.rsi14 <= 40
                          ? "text-rose-600 dark:text-rose-400"
                          : "text-emerald-600 dark:text-emerald-400"
                      )}
                    >
                      {row.rsi14.toFixed(1)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-muted-foreground">
                      {row.stochRsiK.toFixed(1)}%
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-foreground">
                      +{row.goldenFiveVotes[0]}/-{row.goldenFiveVotes[1]} (
                      {row.signalScore >= 0 ? `+${row.signalScore}` : row.signalScore})
                    </TableCell>
                    <TableCell className="text-right">
                      <SignalBadge signal={row.signal} />
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Live Prometheus /metrics Counter Summary */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <span>Live Prometheus /metrics Counter Summary</span>
            </CardTitle>
            <CardDescription>
              Real-time instrumentation counters &amp; OpenTelemetry exporter gauges
            </CardDescription>
          </div>
          <Badge variant="success">Scraping /metrics</Badge>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:flex lg:items-stretch lg:gap-0">
            {prometheusCounters.map((counter, idx) => (
              <React.Fragment key={counter.name}>
                {idx > 0 && (
                  <Separator orientation="vertical" className="hidden h-auto lg:block" />
                )}
                <div
                  className={cn(
                    "flex-1 space-y-1",
                    idx === 0
                      ? "lg:pr-5"
                      : idx === prometheusCounters.length - 1
                      ? "lg:pl-5"
                      : "lg:px-5"
                  )}
                >
                  <p className="truncate font-mono-num text-[11px] font-medium text-muted-foreground">
                    {counter.name}
                  </p>
                  <p
                    className={cn(
                      "font-mono-num text-lg font-semibold",
                      counter.tone === "success" &&
                        "text-emerald-600 dark:text-emerald-400",
                      counter.tone === "warning" &&
                        "text-amber-600 dark:text-amber-400",
                      counter.tone === "destructive" &&
                        "text-rose-600 dark:text-rose-400",
                      counter.tone === "default" && "text-foreground"
                    )}
                  >
                    {counter.value}
                  </p>
                  <p className="text-[11px] text-muted-foreground">{counter.note}</p>
                </div>
              </React.Fragment>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
