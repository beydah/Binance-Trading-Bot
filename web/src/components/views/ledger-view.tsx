"use client";

import * as React from "react";
import NumberFlow from "@number-flow/react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowUpRight, Shield, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { DashboardBundle } from "@/lib/types";
import { cn, formatCurrency, formatNumber, formatTimestamp } from "@/lib/utils";

export function LedgerView({ bundle }: { bundle: DashboardBundle }) {
  const [sideFilter, setSideFilter] = React.useState<"ALL" | "BUY" | "SELL">("ALL");

  const filteredRecords = React.useMemo(() => {
    if (sideFilter === "ALL") return bundle.ledgerRecords;
    return bundle.ledgerRecords.filter((rec) => rec.side === sideFilter);
  }, [bundle.ledgerRecords, sideFilter]);

  const totalNetPnl = React.useMemo(
    () => bundle.dailyPnlBars.reduce((acc, row) => acc + row.netPnlUsdt, 0),
    [bundle.dailyPnlBars]
  );

  const totalFees = React.useMemo(
    () => bundle.dailyPnlBars.reduce((acc, row) => acc + row.feesUsdt, 0),
    [bundle.dailyPnlBars]
  );

  const totalTrades = React.useMemo(
    () => bundle.dailyPnlBars.reduce((acc, row) => acc + row.tradesCount, 0),
    [bundle.dailyPnlBars]
  );

  return (
    <div data-testid="view-ledger" className="space-y-5">
      {/* Daily Realized PnL + Separator-divided Summary Strip */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div className="space-y-1">
            <CardTitle>Daily Realized PnL &amp; Fee Attribution</CardTitle>
            <CardDescription>
              Net realized PnL per UTC trading day alongside spot commission fees
            </CardDescription>
          </div>
          <div className="flex items-center gap-4 text-xs">
            <span className="flex items-center gap-1.5 text-foreground">
              <span className="h-2.5 w-2.5 rounded-xs bg-emerald-500" aria-hidden="true" />
              Positive Net PnL
            </span>
            <span className="flex items-center gap-1.5 text-foreground">
              <span className="h-2.5 w-2.5 rounded-xs bg-rose-500" aria-hidden="true" />
              Loss Day
            </span>
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span className="h-2.5 w-2.5 rounded-xs bg-amber-500" aria-hidden="true" />
              Fees (USDT)
            </span>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          <div className="grid grid-cols-2 gap-4 lg:flex lg:items-stretch lg:gap-0">
            <div className="flex-1 lg:pr-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                10D Net Realized PnL
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-emerald-600 dark:text-emerald-400">
                <NumberFlow
                  locales="en-US"
                  value={totalNetPnl}
                  format={{
                    style: "currency",
                    currency: "USD",
                    signDisplay: "always",
                    maximumFractionDigits: 2,
                  }}
                />
              </p>
              <p className="text-[11px] text-muted-foreground">
                After exchange taker/maker fees
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                10D Commission Fees
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-amber-600 dark:text-amber-400">
                <NumberFlow
                  locales="en-US"
                  value={totalFees}
                  format={{ style: "currency", currency: "USD", maximumFractionDigits: 2 }}
                />
              </p>
              <p className="text-[11px] text-muted-foreground">SQLAlchemy WAL audit</p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:px-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Active Spot OCO Lists
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow locales="en-US" value={bundle.activeOcoOrders.length} />
              </p>
              <p className="text-[11px] text-muted-foreground">
                LIMIT_MAKER + Trailing Stop
              </p>
            </div>

            <Separator orientation="vertical" className="hidden h-auto lg:block" />

            <div className="flex-1 lg:pl-5">
              <p className="text-[11px] font-medium text-muted-foreground">
                10D Executed Fills
              </p>
              <p className="mt-1 font-mono-num text-xl font-semibold text-foreground">
                <NumberFlow locales="en-US" value={totalTrades} />
              </p>
              <p className="text-[11px] text-muted-foreground">
                orders &amp; realized_pnl synced
              </p>
            </div>
          </div>

          <Separator />

          <div className="h-[260px] w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={bundle.dailyPnlBars}
                margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
              >
                <CartesianGrid
                  stroke="var(--border)"
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="day"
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
                  tickFormatter={(val: number) => `$${val}`}
                />
                <ReferenceLine y={0} stroke="var(--border)" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--popover)",
                    border: "1px solid var(--border)",
                    borderRadius: "0.5rem",
                    color: "var(--popover-foreground)",
                    fontSize: "12px",
                  }}
                  formatter={(val, name) => [
                    formatCurrency(Number(val ?? 0)),
                    name === "netPnlUsdt" ? "Net Realized PnL" : "Trading Fees",
                  ]}
                />
                <Bar dataKey="netPnlUsdt" radius={[4, 4, 0, 0]}>
                  {bundle.dailyPnlBars.map((entry) => (
                    <Cell
                      key={entry.day}
                      fill={entry.netPnlUsdt >= 0 ? "#10b981" : "#f43f5e"}
                    />
                  ))}
                </Bar>
                <Bar dataKey="feesUsdt" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      {/* Spot OCO + Trailing BIPS Table */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <span>Spot OCO + Trailing BIPS Protection</span>
            </CardTitle>
            <CardDescription>
              Active exchange-native OCO exit brackets pairing LIMIT_MAKER take-profit with trailing STOP_LOSS_LIMIT
            </CardDescription>
          </div>
          <span className="font-mono-num text-xs text-muted-foreground">
            {bundle.activeOcoOrders.length} active OCO lists
          </span>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Order List</TableHead>
                <TableHead>Symbol</TableHead>
                <TableHead className="text-right">Quantity</TableHead>
                <TableHead className="text-right">Avg Entry</TableHead>
                <TableHead className="text-right">Spot Price</TableHead>
                <TableHead className="text-right">LIMIT_MAKER TP</TableHead>
                <TableHead className="text-right">STOP_LOSS_LIMIT</TableHead>
                <TableHead className="text-right">Trailing BIPS</TableHead>
                <TableHead className="text-right">Open PnL</TableHead>
                <TableHead className="text-right">Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {bundle.activeOcoOrders.map((oco) => {
                const unrealizedPct =
                  ((oco.currentPrice - oco.entryPrice) / oco.entryPrice) * 100;
                const unrealizedUsdt =
                  (oco.currentPrice - oco.entryPrice) * oco.quantity;
                return (
                  <TableRow key={oco.orderListId}>
                    <TableCell className="font-mono-num font-medium text-foreground">
                      {oco.orderListId}
                    </TableCell>
                    <TableCell className="font-mono-num font-semibold text-foreground">
                      {oco.symbol}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-muted-foreground">
                      {formatNumber(oco.quantity, oco.quantity < 1 ? 3 : 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-muted-foreground">
                      ${formatNumber(oco.entryPrice, 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num text-foreground">
                      ${formatNumber(oco.currentPrice, 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num font-medium text-emerald-600 dark:text-emerald-400">
                      ${formatNumber(oco.takeProfitPrice, 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num font-medium text-rose-600 dark:text-rose-400">
                      ${formatNumber(oco.stopPrice, 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono-num">
                      <Badge variant="outline" className="font-mono-num">
                        {oco.trailingDeltaBips} BIPS
                      </Badge>
                    </TableCell>
                    <TableCell
                      className={cn(
                        "text-right font-mono-num font-semibold",
                        unrealizedUsdt >= 0
                          ? "text-emerald-600 dark:text-emerald-400"
                          : "text-rose-600 dark:text-rose-400"
                      )}
                    >
                      {unrealizedUsdt >= 0 ? "+" : ""}
                      {formatCurrency(unrealizedUsdt)} (
                      {unrealizedPct >= 0 ? "+" : ""}
                      {unrealizedPct.toFixed(2)}%)
                    </TableCell>
                    <TableCell className="text-right font-mono-num">
                      <Badge variant="success">{oco.status}</Badge>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* SQLAlchemy Trade Ledger Table with Side Filter */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <Wallet className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <span>SQLAlchemy Execution &amp; Trade Ledger</span>
            </CardTitle>
            <CardDescription>
              Immutable audit trail across `orders` and `realized_pnl` tables
            </CardDescription>
          </div>

          <div
            className="inline-flex rounded-md border border-border bg-muted p-0.5"
            role="group"
            aria-label="Filter ledger by side"
          >
            {(["ALL", "BUY", "SELL"] as const).map((side) => (
              <button
                key={side}
                type="button"
                onClick={() => setSideFilter(side)}
                className={cn(
                  "rounded-sm px-2.5 py-1 font-mono-num text-[11px] font-medium transition-colors cursor-pointer",
                  sideFilter === side
                    ? "bg-background text-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {side}
              </button>
            ))}
          </div>
        </CardHeader>

        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Symbol / Table</TableHead>
                <TableHead>Side / Type</TableHead>
                <TableHead className="text-right">Quantity</TableHead>
                <TableHead className="text-right">Fill Price</TableHead>
                <TableHead className="text-right">Notional</TableHead>
                <TableHead className="text-right">Fee (USDT)</TableHead>
                <TableHead className="text-right">Realized PnL</TableHead>
                <TableHead className="text-right">OCO / BIPS</TableHead>
                <TableHead className="text-right">UTC Time</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredRecords.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="font-mono-num font-medium text-foreground">
                    <div className="flex items-center gap-2">
                      <span>{row.symbol}</span>
                      <Badge variant="outline" className="font-mono-num">
                        {row.table}
                      </Badge>
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <Badge
                        variant={row.side === "BUY" ? "success" : "destructive"}
                        className="font-mono-num"
                      >
                        {row.side === "BUY" ? (
                          <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                        ) : (
                          <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
                        )}
                        {row.side}
                      </Badge>
                      <span className="font-mono-num text-xs text-muted-foreground">
                        {row.order_type}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {formatNumber(row.quantity, row.quantity < 1 ? 4 : 2)}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-foreground">
                    ${formatNumber(row.price, 2)}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {formatCurrency(row.usdt_amount)}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    ${row.fee_usdt.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right font-mono-num">
                    {row.net_pnl_usdt != null ? (
                      <span
                        className={cn(
                          "font-semibold",
                          row.net_pnl_usdt >= 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-rose-600 dark:text-rose-400"
                        )}
                      >
                        {row.net_pnl_usdt >= 0
                          ? `+$${row.net_pnl_usdt.toFixed(2)}`
                          : `-$${Math.abs(row.net_pnl_usdt).toFixed(2)}`}
                        {row.pnl_pct != null &&
                          ` (${row.pnl_pct >= 0 ? "+" : ""}${row.pnl_pct.toFixed(2)}%)`}
                      </span>
                    ) : (
                      <span className="text-xs text-muted-foreground">Open Lot</span>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {row.trailing_delta_bips != null
                      ? `${row.trailing_delta_bips} BIPS`
                      : "—"}
                  </TableCell>
                  <TableCell className="text-right font-mono-num text-muted-foreground">
                    {formatTimestamp(row.created_at)}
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
