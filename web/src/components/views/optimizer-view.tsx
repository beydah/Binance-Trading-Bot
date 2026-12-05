"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Play, SlidersHorizontal } from "lucide-react";
import { Button, QuantSelect } from "@/components/ui/primitives";
import {
  ResponsiveTable,
  type ResponsiveTableColumn,
} from "@/components/ui/responsive-table";
import { runWalkForwardSweep } from "@/lib/demo-data";
import type {
  WalkForwardFold,
  WalkForwardParams,
  WalkForwardSummary,
} from "@/lib/types";
import { cn, formatCurrency } from "@/lib/utils";

const SYMBOL_OPTIONS = [
  { value: "BTCUSDT", label: "BTC / USDT" },
  { value: "ETHUSDT", label: "ETH / USDT" },
  { value: "SOLUSDT", label: "SOL / USDT" },
  { value: "BNBUSDT", label: "BNB / USDT" },
  { value: "AVAXUSDT", label: "AVAX / USDT" },
];

const PERIOD_OPTIONS = [
  { value: "15m", label: "15m Scalp" },
  { value: "30m", label: "30m Intraday" },
  { value: "1h", label: "1h Swing" },
  { value: "4h", label: "4h Position" },
];

const TRAIN_SPLIT_OPTIONS = [
  { value: "65", label: "65% IS / 35% OOS" },
  { value: "70", label: "70% IS / 30% OOS" },
  { value: "75", label: "75% IS / 25% OOS" },
  { value: "80", label: "80% IS / 20% OOS" },
];

export function OptimizerView({
  initialSummary,
}: {
  initialSummary: WalkForwardSummary;
}) {
  const [params, setParams] = React.useState<WalkForwardParams>({
    symbol: initialSummary.symbol,
    period: "4h",
    initialCapital: 1000,
    monthlyAddition: 100,
    trainRatioPct: 70,
    folds: 6,
  });
  const [summary, setSummary] = React.useState<WalkForwardSummary>(initialSummary);
  const [sweeping, setSweeping] = React.useState(false);

  const handleRunSweep = () => {
    setSweeping(true);
    setTimeout(() => {
      setSummary(runWalkForwardSweep(params));
      setSweeping(false);
    }, 180);
  };

  const foldColumns: ResponsiveTableColumn<WalkForwardFold>[] = [
    {
      key: "fold",
      header: "Fold / Window",
      isRowHeader: true,
      renderCell: (row) => (
        <span className="font-mono-num text-[#f1f5f9]">
          Fold {row.fold} ({row.windowLabel})
        </span>
      ),
    },
    {
      key: "isRoi",
      header: "IS ROI",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          +{row.isRoiPct.toFixed(2)}%
        </span>
      ),
    },
    {
      key: "oosRoi",
      header: "OOS ROI",
      align: "right",
      renderCell: (row) => (
        <span
          className={cn(
            "font-mono-num font-semibold",
            row.oosRoiPct >= 0 ? "text-[#6ee7b7]" : "text-[#fda4af]"
          )}
        >
          {row.oosRoiPct >= 0 ? `+${row.oosRoiPct.toFixed(2)}%` : `${row.oosRoiPct.toFixed(2)}%`}
        </span>
      ),
    },
    {
      key: "sharpe",
      header: "IS -> OOS Sharpe",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#7dd3fc]">
          {row.isSharpe.toFixed(2)} -&gt; {row.oosSharpe.toFixed(2)}
        </span>
      ),
    },
    {
      key: "dd",
      header: "OOS Max DD",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#fcd34d]">
          {row.oosMaxDrawdownPct.toFixed(2)}%
        </span>
      ),
    },
    {
      key: "winRate",
      header: "Win Rate",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          {row.winRatePct.toFixed(1)}%
        </span>
      ),
    },
    {
      key: "params",
      header: "Best EMA / RSI",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#94a3b8]">
          EMA({row.bestEmaFast}) / RSI({row.bestRsiLower})
        </span>
      ),
    },
    {
      key: "stability",
      header: "Stability",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num font-semibold text-[#6ee7b7]">
          {row.stabilityScore.toFixed(1)}%
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Walk-Forward Optimization Controls */}
      <section className="quant-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
            <h2 className="text-base font-semibold text-[#f1f5f9]">
              Walk-Forward Optimization Sweep
            </h2>
          </div>
          <Button variant="primary" size="md" onClick={handleRunSweep} disabled={sweeping}>
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{sweeping ? "Running Sweep..." : "Run Walk-Forward Sweep"}</span>
          </Button>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-[#94a3b8]">
              Trading Pair
            </label>
            <QuantSelect
              value={params.symbol}
              onValueChange={(symbol) => setParams((p) => ({ ...p, symbol }))}
              options={SYMBOL_OPTIONS}
              ariaLabel="Walk-Forward Trading Pair"
              className="w-full"
            />
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-[#94a3b8]">
              Candle Interval
            </label>
            <QuantSelect
              value={params.period}
              onValueChange={(period) =>
                setParams((p) => ({
                  ...p,
                  period: period as WalkForwardParams["period"],
                }))
              }
              options={PERIOD_OPTIONS}
              ariaLabel="Walk-Forward Candle Interval"
              className="w-full"
            />
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-[#94a3b8]">
              IS / OOS Split
            </label>
            <QuantSelect
              value={String(params.trainRatioPct)}
              onValueChange={(val) =>
                setParams((p) => ({ ...p, trainRatioPct: Number(val) }))
              }
              options={TRAIN_SPLIT_OPTIONS}
              ariaLabel="In-Sample vs Out-of-Sample Split"
              className="w-full"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="wf-initial-cap"
              className="block text-xs font-medium text-[#94a3b8]"
            >
              Initial Capital (USDT)
            </label>
            <input
              id="wf-initial-cap"
              type="number"
              min={100}
              step={100}
              value={params.initialCapital}
              onChange={(e) =>
                setParams((p) => ({
                  ...p,
                  initialCapital: Math.max(100, Number(e.target.value) || 100),
                }))
              }
              className="h-9 w-full rounded-lg border border-[#334155] bg-[#0c121f] px-3 font-mono-num text-sm text-[#f1f5f9] focus-visible:outline-2 focus-visible:outline-[#38bdf8]"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="wf-monthly-dca"
              className="block text-xs font-medium text-[#94a3b8]"
            >
              Monthly DCA (USDT)
            </label>
            <input
              id="wf-monthly-dca"
              type="number"
              min={0}
              step={50}
              value={params.monthlyAddition}
              onChange={(e) =>
                setParams((p) => ({
                  ...p,
                  monthlyAddition: Math.max(0, Number(e.target.value) || 0),
                }))
              }
              className="h-9 w-full rounded-lg border border-[#334155] bg-[#0c121f] px-3 font-mono-num text-sm text-[#f1f5f9] focus-visible:outline-2 focus-visible:outline-[#38bdf8]"
            />
          </div>
        </div>
      </section>

      {/* Parameter Stability & Sharpe Cards */}
      <section aria-label="Walk-Forward Validation Metrics">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Parameter Stability Score</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#6ee7b7]">
              <NumberFlow
                value={summary.parameterStabilityPct}
                suffix="%"
                format={{ maximumFractionDigits: 1 }}
              />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">IS/OOS dispersion guard</p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Stitched OOS Sharpe</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#7dd3fc]">
              <NumberFlow
                value={summary.oosSharpe}
                format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              In-Sample {summary.isSharpe.toFixed(2)}
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Stitched OOS ROI</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#6ee7b7]">
              <NumberFlow
                value={summary.oosRoiPct}
                suffix="%"
                format={{ signDisplay: "always", maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 font-mono-num text-xs text-[#94a3b8]">
              {summary.totalOosTrades} OOS executions
            </p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Profit Factor (OOS)</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#f1f5f9]">
              <NumberFlow
                value={summary.profitFactor}
                format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">Gross win / loss ratio</p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Max OOS Drawdown</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#fcd34d]">
              <NumberFlow
                value={summary.oosMaxDrawdownPct}
                suffix="%"
                format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">Worst rolling fold peak-trough</p>
          </div>
        </div>
      </section>

      {/* Stitched OOS vs IS Equity Curve */}
      <section className="quant-card p-5 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#f1f5f9]">
              Stitched Out-of-Sample vs In-Sample Equity Curve
            </h2>
            <p className="mt-0.5 text-xs text-[#94a3b8]">
              {summary.symbol} ({summary.period}) rolling walk-forward validation across{" "}
              {summary.folds.length} anchored folds
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <span className="flex items-center gap-2 text-[#cbd5e1]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#34d399]" aria-hidden="true" />
              OOS Stitched
            </span>
            <span className="flex items-center gap-2 text-[#cbd5e1]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#38bdf8]" aria-hidden="true" />
              In-Sample Fit
            </span>
            <span className="flex items-center gap-2 text-[#94a3b8]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#64748b]" aria-hidden="true" />
              DCA Buy & Hold
            </span>
          </div>
        </div>

        <div className="mt-4 h-[310px] w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={summary.curve}
              margin={{ top: 10, right: 16, left: 0, bottom: 0 }}
            >
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="step"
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
                tickFormatter={(val: number) => `$${val.toFixed(0)}`}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#101726",
                  border: "1px solid #334155",
                  borderRadius: "0.5rem",
                  color: "#f1f5f9",
                  fontSize: "12px",
                }}
                formatter={(val, name) => [
                  formatCurrency(Number(val ?? 0)),
                  name === "oosStitchedEquity"
                    ? "OOS Stitched"
                    : name === "inSampleEquity"
                    ? "In-Sample"
                    : "DCA Buy & Hold",
                ]}
              />
              <Line
                type="monotone"
                dataKey="buyHoldEquity"
                stroke="#64748b"
                strokeWidth={1.75}
                strokeDasharray="4 4"
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="inSampleEquity"
                stroke="#38bdf8"
                strokeWidth={2}
                dot={{ r: 3, fill: "#38bdf8" }}
              />
              <Line
                type="monotone"
                dataKey="oosStitchedEquity"
                stroke="#34d399"
                strokeWidth={2.5}
                dot={{ r: 3.5, fill: "#34d399" }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Fold-by-Fold IS -> OOS Table */}
      <section className="quant-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-[#f1f5f9]">
              Fold-by-Fold IS -&gt; OOS Breakdown
            </h2>
            <p className="mt-0.5 text-xs text-[#94a3b8]">
              Anchors optimal EMA/RSI parameters from in-sample window onto unseen out-of-sample
              bars
            </p>
          </div>
          <span className="font-mono-num text-xs text-[#94a3b8]">
            {summary.folds.length} validation folds
          </span>
        </div>

        <ResponsiveTable
          caption="Walk-Forward Optimization Fold-by-Fold Breakdown"
          captionId="wf-folds-caption"
          columns={foldColumns}
          rows={summary.folds}
          getRowKey={(row) => row.fold}
        />
      </section>
    </div>
  );
}
