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
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import {
  Button,
  QuantSelect,
  RiskLevelBadge,
  SignalBadge,
} from "@/components/ui/primitives";
import {
  ResponsiveTable,
  type ResponsiveTableColumn,
} from "@/components/ui/responsive-table";
import { requestAiAssessment } from "@/lib/api-client";
import type {
  DashboardBundle,
  GeminiSignalAssessment,
  GoldenFiveTimeframeRow,
} from "@/lib/types";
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
  onAssessmentUpdated,
}: {
  bundle: DashboardBundle;
  onAssessmentUpdated: (symbol: string, assessment: GeminiSignalAssessment) => void;
}) {
  const [selectedSymbol, setSelectedSymbol] = React.useState("BTCUSDT");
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
      const res = await requestAiAssessment(selectedSymbol, "1h", bundle.aiAssessments);
      setAiSource(res.source);
      onAssessmentUpdated(selectedSymbol, res.assessment);
    } finally {
      setEvaluating(false);
    }
  };

  const goldenColumns: ResponsiveTableColumn<GoldenFiveTimeframeRow>[] = [
    {
      key: "pair",
      header: "Pair / TF",
      isRowHeader: true,
      renderCell: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-mono-num font-semibold text-[#f1f5f9]">
            {row.symbol}
          </span>
          <span className="rounded border border-[#334155] bg-[#0c121f] px-1.5 py-0.5 font-mono-num text-[11px] text-[#cbd5e1]">
            {row.timeframe}
          </span>
        </div>
      ),
    },
    {
      key: "price",
      header: "Spot Price",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#f1f5f9]">
          ${formatNumber(row.price, row.price > 100 ? 2 : 3)}
        </span>
      ),
    },
    {
      key: "ema20",
      header: "EMA(20)",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          ${formatNumber(row.ema20, row.ema20 > 100 ? 2 : 3)}
        </span>
      ),
    },
    {
      key: "smaStack",
      header: "SMA 40 / 80 / 160",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-xs text-[#94a3b8]">
          {formatNumber(row.sma40, 0)} / {formatNumber(row.sma80, 0)} /{" "}
          {formatNumber(row.sma160, 0)}
        </span>
      ),
    },
    {
      key: "rsi",
      header: "RSI(14)",
      align: "right",
      renderCell: (row) => (
        <span
          className={cn(
            "font-mono-num font-medium",
            row.rsi14 >= 65
              ? "text-[#fcd34d]"
              : row.rsi14 <= 40
              ? "text-[#fda4af]"
              : "text-[#6ee7b7]"
          )}
        >
          {row.rsi14.toFixed(1)}
        </span>
      ),
    },
    {
      key: "stochRsi",
      header: "StochRSI %K",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          {row.stochRsiK.toFixed(1)}%
        </span>
      ),
    },
    {
      key: "votes",
      header: "Golden-Five Votes",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#f1f5f9]">
          +{row.goldenFiveVotes[0]} / -{row.goldenFiveVotes[1]} (score{" "}
          {row.signalScore >= 0 ? `+${row.signalScore}` : row.signalScore})
        </span>
      ),
    },
    {
      key: "signal",
      header: "Signal",
      align: "right",
      renderCell: (row) => <SignalBadge signal={row.signal} />,
    },
  ];

  return (
    <div className="space-y-6">
      {/* Animated KPI Strip */}
      <section aria-label="Portfolio Key Performance Indicators">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Portfolio Equity</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#f1f5f9]">
              <NumberFlow
                value={bundle.kpis.equityUsdt}
                format={{ style: "currency", currency: "USD", maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              BTC ${formatNumber(bundle.kpis.btcPrice, 2)}
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">24h Realized PnL</p>
            <div
              className={cn(
                "mt-2 font-mono-num text-2xl font-semibold",
                bundle.kpis.dailyPnlUsdt >= 0 ? "text-[#6ee7b7]" : "text-[#fda4af]"
              )}
            >
              <NumberFlow
                value={bundle.kpis.dailyPnlUsdt}
                format={{
                  style: "currency",
                  currency: "USD",
                  signDisplay: "always",
                  maximumFractionDigits: 2,
                }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#cbd5e1]">
              <NumberFlow
                value={bundle.kpis.dailyPnlPct}
                suffix="%"
                format={{ signDisplay: "always", maximumFractionDigits: 2 }}
              />{" "}
              intraday
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Annualized Sharpe</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#7dd3fc]">
              <NumberFlow
                value={bundle.kpis.sharpeRatio}
                format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              Win Rate{" "}
              <NumberFlow
                value={bundle.kpis.winRatePct}
                suffix="%"
                format={{ maximumFractionDigits: 1 }}
              />
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Strategy ROI (30D)</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#6ee7b7]">
              <NumberFlow
                value={bundle.kpis.roiPct}
                suffix="%"
                format={{ signDisplay: "always", maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              ETH ${formatNumber(bundle.kpis.ethPrice, 2)}
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Max Drawdown</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#fcd34d]">
              <NumberFlow
                value={bundle.kpis.maxDrawdownPct}
                suffix="%"
                format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              Limit {bundle.riskStatus.max_daily_drawdown_pct.toFixed(1)}% daily
            </p>
          </div>
        </div>
      </section>

      {/* Main Split: Tremor-style Equity Chart + Gemini 3.8 Flash Signal Assessment */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <section className="quant-card p-5 xl:col-span-7 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-[#f1f5f9]">
                Portfolio Equity & Benchmark
              </h2>
              <p className="mt-0.5 text-xs text-[#94a3b8]">
                Golden-Five Spot DCA Strategy vs Passive BTC/ETH Equal-Weight Benchmark
              </p>
            </div>
            <div
              className="inline-flex rounded-lg border border-[#1e293b] bg-[#0c121f] p-0.5"
              role="group"
              aria-label="Equity chart range"
            >
              {(["7D", "14D", "ALL"] as const).map((range) => (
                <button
                  key={range}
                  type="button"
                  onClick={() => setChartRange(range)}
                  className={cn(
                    "rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer",
                    chartRange === range
                      ? "bg-[#1e293b] text-[#f1f5f9]"
                      : "text-[#94a3b8] hover:text-[#f1f5f9]"
                  )}
                >
                  {range}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-5 text-xs">
            <div className="flex items-center gap-2 text-[#cbd5e1]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#38bdf8]" aria-hidden="true" />
              <span>Golden-Five Equity</span>
            </div>
            <div className="flex items-center gap-2 text-[#94a3b8]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#64748b]" aria-hidden="true" />
              <span>Spot Benchmark</span>
            </div>
          </div>

          <div className="mt-4 h-[300px] w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={chartData}
                margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="equityFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="date"
                  stroke="#94a3b8"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#1e293b" }}
                  tickLine={false}
                />
                <YAxis
                  stroke="#94a3b8"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  domain={["dataMin - 800", "dataMax + 800"]}
                  tickFormatter={(val: number) => `$${(val / 1000).toFixed(1)}k`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#101726",
                    border: "1px solid #334155",
                    borderRadius: "0.5rem",
                    color: "#f1f5f9",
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
                  stroke="#64748b"
                  strokeWidth={1.75}
                  strokeDasharray="4 4"
                  fill="transparent"
                />
                <Area
                  type="monotone"
                  dataKey="portfolioEquity"
                  stroke="#38bdf8"
                  strokeWidth={2.25}
                  fill="url(#equityFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Gemini 3.8 Flash Structured Signal Assessment */}
        <section className="quant-card p-5 xl:col-span-5 flex flex-col justify-between gap-4">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
                <h2 className="text-base font-semibold text-[#f1f5f9]">
                  Gemini 3.8 Flash Signal Assessment
                </h2>
              </div>
              <span className="rounded-full border border-[#334155] bg-[#0c121f] px-2.5 py-0.5 font-mono-num text-[11px] text-[#cbd5e1]">
                {aiSource === "live" ? "Live Interactions API" : "Schema Snapshot"}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <QuantSelect
                value={selectedSymbol}
                onValueChange={setSelectedSymbol}
                options={SYMBOL_OPTIONS}
                ariaLabel="Select symbol for Gemini signal assessment"
                className="w-36"
              />
              <Button
                variant="secondary"
                size="md"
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

            <div className="flex flex-wrap items-center gap-2.5 rounded-lg border border-[#1e293b] bg-[#0c121f] p-3">
              <SignalBadge signal={activeAssessment.action} />
              <RiskLevelBadge level={activeAssessment.risk_level} />
              <span className="font-mono-num text-xs text-[#cbd5e1]">
                Regime: {activeAssessment.market_regime}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-2.5">
                <p className="text-[11px] text-[#94a3b8]">Confidence</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-[#f1f5f9]">
                  <NumberFlow
                    value={activeAssessment.confidence * 100}
                    suffix="%"
                    format={{ maximumFractionDigits: 0 }}
                  />
                </p>
              </div>
              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-2.5">
                <p className="text-[11px] text-[#94a3b8]">Sizing</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-[#7dd3fc]">
                  <NumberFlow
                    value={activeAssessment.suggested_position_pct}
                    suffix="%"
                    format={{ maximumFractionDigits: 1 }}
                  />
                </p>
              </div>
              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-2.5">
                <p className="text-[11px] text-[#94a3b8]">Stop Loss</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-[#fda4af]">
                  {activeAssessment.stop_loss_price != null
                    ? `$${formatNumber(activeAssessment.stop_loss_price, 2)}`
                    : "—"}
                </p>
              </div>
              <div className="rounded-lg border border-[#1e293b] bg-[#0c121f] p-2.5">
                <p className="text-[11px] text-[#94a3b8]">Take Profit</p>
                <p className="mt-1 font-mono-num text-sm font-semibold text-[#6ee7b7]">
                  {activeAssessment.take_profit_price != null
                    ? `$${formatNumber(activeAssessment.take_profit_price, 2)}`
                    : "—"}
                </p>
              </div>
            </div>

            <p className="text-sm leading-relaxed text-[#cbd5e1]">
              {activeAssessment.rationale}
            </p>

            <div className="space-y-2">
              <p className="text-xs font-semibold text-[#f1f5f9]">Key Factors</p>
              <ul className="space-y-1.5 text-xs text-[#cbd5e1]">
                {activeAssessment.key_factors.map((factor) => (
                  <li key={factor} className="flex items-start gap-2">
                    <CheckCircle2
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#34d399]"
                      aria-hidden="true"
                    />
                    <span>{factor}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-2">
              <p className="text-xs font-semibold text-[#f1f5f9]">Risk Warnings</p>
              <ul className="space-y-1.5 text-xs text-[#fcd34d]">
                {activeAssessment.risk_warnings.map((warning) => (
                  <li key={warning} className="flex items-start gap-2">
                    <AlertTriangle
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#fbbf24]"
                      aria-hidden="true"
                    />
                    <span>{warning}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      </div>

      {/* Multi-Timeframe Golden-Five Signal Matrix */}
      <section className="quant-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#f1f5f9]">
              Multi-Timeframe Golden-Five Signal Matrix
            </h2>
            <p className="mt-0.5 text-xs text-[#94a3b8]">
              Deterministic Pandas/NumPy alignment across EMA(20), SMA(40/80/160), RSI(14),
              and StochRSI %K
            </p>
          </div>
          <span className="font-mono-num text-xs text-[#94a3b8]">
            {bundle.goldenFiveMatrix.length} active indicator snapshots
          </span>
        </div>

        <ResponsiveTable
          caption="Multi-Timeframe Golden-Five Signal Matrix"
          captionId="golden-five-matrix-caption"
          columns={goldenColumns}
          rows={bundle.goldenFiveMatrix}
          getRowKey={(row) => `${row.symbol}-${row.timeframe}`}
        />
      </section>
    </div>
  );
}
