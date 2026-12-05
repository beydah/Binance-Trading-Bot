"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Play, SlidersHorizontal } from "lucide-react";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { runWalkForwardSweep } from "@/lib/demo-data";
import type { WalkForwardParams, WalkForwardSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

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
  selectedSymbol,
}: {
  initialSummary: WalkForwardSummary;
  selectedSymbol: string;
}) {
  const [params, setParams] = React.useState<WalkForwardParams>({
    symbol: selectedSymbol || initialSummary.symbol,
    period: "4h",
    initialCapital: 1000,
    monthlyAddition: 100,
    trainRatioPct: 70,
    folds: 6,
  });
  const [summary, setSummary] = React.useState<WalkForwardSummary>(() =>
    runWalkForwardSweep({
      symbol: selectedSymbol || initialSummary.symbol,
      period: "4h",
      initialCapital: 1000,
      monthlyAddition: 100,
      trainRatioPct: 70,
      folds: 6,
    })
  );
  const [sweeping, setSweeping] = React.useState(false);

  React.useEffect(() => {
    setParams((prev) => ({ ...prev, symbol: selectedSymbol }));
    setSummary((prev) =>
      runWalkForwardSweep({
        ...params,
        symbol: selectedSymbol,
      }) ?? prev
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSymbol]);

  const handleRunSweep = () => {
    setSweeping(true);
    setTimeout(() => {
      setSummary(runWalkForwardSweep(params));
      setSweeping(false);
    }, 180);
  };

  const rankedFolds = React.useMemo(
    () =>
      [...summary.folds].sort(
        (a, b) => b.oosSharpe - a.oosSharpe || b.stabilityScore - a.stabilityScore
      ),
    [summary.folds]
  );

  return (
    <div data-testid="view-optimizer" className="space-y-5">
      {/* Walk-Forward Sweep Controls + Separator-divided Summary Strip */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <SlidersHorizontal
                className="h-4 w-4 text-muted-foreground"
                aria-hidden="true"
              />
              <span>Walk-Forward Optimization Sweep</span>
            </CardTitle>
            <CardDescription>
              Rolling anchored in-sample parameter search validated against unseen out-of-sample windows
            </CardDescription>
          </div>
          <Button
            variant="default"
            size="default"
            onClick={handleRunSweep}
            disabled={sweeping}
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{sweeping ? "Running Sweep..." : "Run Walk-Forward Sweep"}</span>
          </Button>
        </CardHeader>

        <CardContent className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-muted-foreground">
                Trading Pair
              </label>
              <Select
                value={params.symbol}
                onValueChange={(symbol) => setParams((p) => ({ ...p, symbol }))}
                options={SYMBOL_OPTIONS}
                ariaLabel="Walk-Forward Trading Pair"
                className="w-full"
              />
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-muted-foreground">
                Candle Interval
              </label>
              <Select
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
              <label className="block text-xs font-medium text-muted-foreground">
                IS / OOS Split
              </label>
              <Select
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
                className="block text-xs font-medium text-muted-foreground"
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
                className="h-8 w-full rounded-md border border-input bg-background px-3 font-mono-num text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="wf-monthly-dca"
                className="block text-xs font-medium text-muted-foreground"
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
                className="h-8 w-full rounded-md border border-input bg-background px-3 font-mono-num text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
          </div>

          <Separator />

          {/* Horizontal Summary Strip (NO 5-card grid) */}
          <div className="grid grid-cols-2 gap-4 lg:flex lg:items-stretch lg:gap-0">
            <div className="flex-1 lg:pr-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Parameter Stability
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-emerald-600 dark:text-emerald-400">
                <NumberFlow
                  locales="en-US"
                  value={summary.parameterStabilityPct}
                  suffix="%"
                  format={{ maximumFractionDigits: 1 }}
                />
              </p>
              <p className="text-[11px] text-muted-foreground">IS/OOS dispersion guard</p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Stitched OOS Sharpe
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow
                  locales="en-US"
                  value={summary.oosSharpe}
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                In-Sample {summary.isSharpe.toFixed(2)}
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Stitched OOS ROI
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-emerald-600 dark:text-emerald-400">
                <NumberFlow
                  locales="en-US"
                  value={summary.oosRoiPct}
                  suffix="%"
                  format={{ signDisplay: "always", maximumFractionDigits: 2 }}
                />
              </p>
              <p className="font-mono-num text-[11px] text-muted-foreground">
                {summary.totalOosTrades} OOS executions
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Profit Factor (OOS)
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow
                  locales="en-US"
                  value={summary.profitFactor}
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="text-[11px] text-muted-foreground">Gross win / loss ratio</p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:pl-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Max OOS Drawdown
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-amber-600 dark:text-amber-400">
                <NumberFlow
                  locales="en-US"
                  value={summary.oosMaxDrawdownPct}
                  suffix="%"
                  format={{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}
                />
              </p>
              <p className="text-[11px] text-muted-foreground">
                Worst rolling peak-trough
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Rolling IS vs OOS BarChart */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div className="space-y-1">
            <CardTitle>Rolling In-Sample vs Out-of-Sample Return (%)</CardTitle>
            <CardDescription>
              {summary.symbol} ({summary.period}) across {summary.folds.length} rolling walk-forward folds
            </CardDescription>
          </div>
          <div className="flex items-center gap-4 text-xs">
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span className="h-2.5 w-2.5 rounded-xs bg-zinc-500" aria-hidden="true" />
              In-Sample ROI %
            </span>
            <span className="flex items-center gap-1.5 text-foreground">
              <span className="h-2.5 w-2.5 rounded-xs bg-emerald-500" aria-hidden="true" />
              Out-of-Sample ROI %
            </span>
          </div>
        </CardHeader>

        <CardContent>
          <div className="h-[300px] w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={summary.folds}
                margin={{ top: 10, right: 16, left: 0, bottom: 0 }}
              >
                <CartesianGrid
                  stroke="var(--border)"
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="windowLabel"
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
                  tickFormatter={(val: number) => `${val}%`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--popover)",
                    border: "1px solid var(--border)",
                    borderRadius: "0.5rem",
                    color: "var(--popover-foreground)",
                    fontSize: "12px",
                  }}
                  formatter={(val, name) => [
                    `${Number(val ?? 0).toFixed(2)}%`,
                    name === "isRoiPct" ? "In-Sample ROI" : "Out-of-Sample ROI",
                  ]}
                />
                <Bar dataKey="isRoiPct" fill="#71717a" radius={[4, 4, 0, 0]} />
                <Bar dataKey="oosRoiPct" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      {/* Ranked Parameter Table */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle>Ranked Parameter Sweep Results</CardTitle>
            <CardDescription>
              Walk-forward parameter sets ordered by out-of-sample Sharpe ratio and IS/OOS stability
            </CardDescription>
          </div>
          <span className="font-mono-num text-xs text-muted-foreground">
            {rankedFolds.length} ranked folds
          </span>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Rank</TableHead>
                <TableHead>Fold / Window</TableHead>
                <TableHead>Optimal Parameters</TableHead>
                <TableHead className="text-right">IS ROI</TableHead>
                <TableHead className="text-right">OOS ROI</TableHead>
                <TableHead className="text-right">IS &rarr; OOS Sharpe</TableHead>
                <TableHead className="text-right">OOS Max DD</TableHead>
                <TableHead className="text-right">Win Rate</TableHead>
                <TableHead className="text-right">Stability</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rankedFolds.map((row, idx) => (
                <TableRow key={row.fold}>
                  <TableCell className="font-mono-num">
                    <Badge variant={idx === 0 ? "success" : "outline"}>
                      #{idx + 1}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono-num font-medium text-foreground">
                    Fold {row.fold} ({row.windowLabel})
                  </TableCell>
                  <TableCell className="font-mono-num text-muted-foreground">
                    EMA({row.bestEmaFast}) / RSI({row.bestRsiLower})
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    +{row.isRoiPct.toFixed(2)}%
                  </TableCell>
                  <TableCell
                    className={cn(
                      "text-right font-mono-num font-semibold",
                      row.oosRoiPct >= 0
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-rose-600 dark:text-rose-400"
                    )}
                  >
                    {row.oosRoiPct >= 0
                      ? `+${row.oosRoiPct.toFixed(2)}%`
                      : `${row.oosRoiPct.toFixed(2)}%`}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-foreground">
                    {row.isSharpe.toFixed(2)} &rarr; {row.oosSharpe.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-amber-600 dark:text-amber-400">
                    {row.oosMaxDrawdownPct.toFixed(2)}%
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {row.winRatePct.toFixed(1)}%
                  </TableCell>
                  <TableCell className="text-right font-mono-num font-semibold text-emerald-600 dark:text-emerald-400">
                    {row.stabilityScore.toFixed(1)}%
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
