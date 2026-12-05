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
import {
  ResponsiveTable,
  type ResponsiveTableColumn,
} from "@/components/ui/responsive-table";
import type { DashboardBundle, LedgerOrderRecord } from "@/lib/types";
import { cn, formatCurrency, formatNumber, formatTimestamp } from "@/lib/utils";

export function LedgerView({ bundle }: { bundle: DashboardBundle }) {
  const [tableFilter, setTableFilter] = React.useState<"ALL" | "orders" | "realized_pnl">(
    "ALL"
  );

  const filteredRecords = React.useMemo(() => {
    if (tableFilter === "ALL") return bundle.ledgerRecords;
    return bundle.ledgerRecords.filter((rec) => rec.table === tableFilter);
  }, [bundle.ledgerRecords, tableFilter]);

  const totalNetPnl = React.useMemo(
    () =>
      bundle.dailyPnlBars.reduce((acc, row) => acc + row.netPnlUsdt, 0),
    [bundle.dailyPnlBars]
  );

  const totalFees = React.useMemo(
    () =>
      bundle.dailyPnlBars.reduce((acc, row) => acc + row.feesUsdt, 0),
    [bundle.dailyPnlBars]
  );

  const totalTrades = React.useMemo(
    () =>
      bundle.dailyPnlBars.reduce((acc, row) => acc + row.tradesCount, 0),
    [bundle.dailyPnlBars]
  );

  const ledgerColumns: ResponsiveTableColumn<LedgerOrderRecord>[] = [
    {
      key: "symbol",
      header: "Symbol / Table",
      isRowHeader: true,
      renderCell: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-mono-num font-semibold text-[#f1f5f9]">
            {row.symbol}
          </span>
          <span className="rounded border border-[#334155] bg-[#0c121f] px-1.5 py-0.5 font-mono-num text-[11px] text-[#94a3b8]">
            {row.table}
          </span>
        </div>
      ),
    },
    {
      key: "side",
      header: "Side / Type",
      renderCell: (row) => (
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono-num text-xs font-semibold",
              row.side === "BUY"
                ? "bg-[#34d399]/10 text-[#6ee7b7] border border-[#34d399]/40"
                : "bg-[#fb7185]/10 text-[#fda4af] border border-[#fb7185]/40"
            )}
          >
            {row.side === "BUY" ? (
              <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
            ) : (
              <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
            )}
            {row.side}
          </span>
          <span className="font-mono-num text-xs text-[#94a3b8]">{row.order_type}</span>
        </div>
      ),
    },
    {
      key: "qty",
      header: "Quantity",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          {formatNumber(row.quantity, row.quantity < 1 ? 4 : 2)}
        </span>
      ),
    },
    {
      key: "price",
      header: "Fill Price",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#f1f5f9]">
          ${formatNumber(row.price, 2)}
        </span>
      ),
    },
    {
      key: "notional",
      header: "Notional",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#cbd5e1]">
          {formatCurrency(row.usdt_amount)}
        </span>
      ),
    },
    {
      key: "fee",
      header: "Fee (USDT)",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-[#94a3b8]">
          ${row.fee_usdt.toFixed(2)}
        </span>
      ),
    },
    {
      key: "netPnl",
      header: "Realized PnL",
      align: "right",
      renderCell: (row) =>
        row.net_pnl_usdt != null ? (
          <span
            className={cn(
              "font-mono-num font-semibold",
              row.net_pnl_usdt >= 0 ? "text-[#6ee7b7]" : "text-[#fda4af]"
            )}
          >
            {row.net_pnl_usdt >= 0
              ? `+$${row.net_pnl_usdt.toFixed(2)}`
              : `-$${Math.abs(row.net_pnl_usdt).toFixed(2)}`}{" "}
            ({row.pnl_pct != null ? `${row.pnl_pct >= 0 ? "+" : ""}${row.pnl_pct.toFixed(2)}%` : ""})
          </span>
        ) : (
          <span className="font-mono-num text-xs text-[#94a3b8]">Open Lot</span>
        ),
    },
    {
      key: "bips",
      header: "OCO / BIPS",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-xs text-[#cbd5e1]">
          {row.trailing_delta_bips != null ? `${row.trailing_delta_bips} BIPS` : "—"}
        </span>
      ),
    },
    {
      key: "time",
      header: "UTC Timestamp",
      align: "right",
      renderCell: (row) => (
        <span className="font-mono-num text-xs text-[#94a3b8]">
          {formatTimestamp(row.created_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Ledger Summary Strip */}
      <section aria-label="Ledger Accounting Summary">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">10D Net Realized PnL</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#6ee7b7]">
              <NumberFlow
                value={totalNetPnl}
                format={{
                  style: "currency",
                  currency: "USD",
                  signDisplay: "always",
                  maximumFractionDigits: 2,
                }}
              />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">After exchange taker/maker fees</p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">10D Commission Fees</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#fcd34d]">
              <NumberFlow
                value={totalFees}
                format={{ style: "currency", currency: "USD", maximumFractionDigits: 2 }}
              />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">SQLAlchemy WAL fee audit</p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">Active Spot OCO Lists</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#7dd3fc]">
              <NumberFlow value={bundle.activeOcoOrders.length} />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">LIMIT_MAKER + Trailing Stop</p>
          </div>

          <div className="quant-card p-4">
            <p className="text-xs font-medium text-[#94a3b8]">10D Executed Fills</p>
            <div className="mt-2 font-mono-num text-2xl font-semibold text-[#f1f5f9]">
              <NumberFlow value={totalTrades} />
            </div>
            <p className="mt-1 text-xs text-[#94a3b8]">orders & realized_pnl synced</p>
          </div>
        </div>
      </section>

      {/* Daily Realized PnL & Fee BarChart */}
      <section className="quant-card p-5 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#f1f5f9]">
              Daily Realized PnL & Fee Attribution
            </h2>
            <p className="mt-0.5 text-xs text-[#94a3b8]">
              Net realized PnL per UTC trading day alongside spot commission fees
            </p>
          </div>
          <div className="flex items-center gap-4 text-xs">
            <span className="flex items-center gap-1.5 text-[#cbd5e1]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#34d399]" aria-hidden="true" />
              Positive Net PnL
            </span>
            <span className="flex items-center gap-1.5 text-[#cbd5e1]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#fb7185]" aria-hidden="true" />
              Loss Day
            </span>
            <span className="flex items-center gap-1.5 text-[#94a3b8]">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#fbbf24]" aria-hidden="true" />
              Fees (USDT)
            </span>
          </div>
        </div>

        <div className="mt-4 h-[290px] w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={bundle.dailyPnlBars}
              margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
            >
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="day"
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
                tickFormatter={(val: number) => `$${val}`}
              />
              <ReferenceLine y={0} stroke="#334155" />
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
                  name === "netPnlUsdt" ? "Net Realized PnL" : "Trading Fees",
                ]}
              />
              <Bar dataKey="netPnlUsdt" radius={[4, 4, 0, 0]}>
                {bundle.dailyPnlBars.map((entry) => (
                  <Cell
                    key={entry.day}
                    fill={entry.netPnlUsdt >= 0 ? "#34d399" : "#fb7185"}
                  />
                ))}
              </Bar>
              <Bar dataKey="feesUsdt" fill="#fbbf24" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Active Spot OCO Cards */}
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
          <h2 className="text-base font-semibold text-[#f1f5f9]">
            Active Spot OCO Protection (LIMIT_MAKER TP + Trailing Delta BIPS)
          </h2>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {bundle.activeOcoOrders.map((oco) => {
            const unrealizedPct =
              ((oco.currentPrice - oco.entryPrice) / oco.entryPrice) * 100;
            const unrealizedUsdt = (oco.currentPrice - oco.entryPrice) * oco.quantity;
            return (
              <div key={oco.orderListId} className="quant-card p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <p className="font-mono-num text-base font-semibold text-[#f1f5f9]">
                      {oco.symbol}
                    </p>
                    <p className="font-mono-num text-xs text-[#94a3b8]">
                      {oco.orderListId} · {oco.quantity} units
                    </p>
                  </div>
                  <span className="rounded-full border border-[#38bdf8]/40 bg-[#38bdf8]/10 px-2.5 py-0.5 font-mono-num text-[11px] font-semibold text-[#7dd3fc]">
                    {oco.trailingDeltaBips} BIPS
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2.5 rounded-lg border border-[#1e293b] bg-[#0c121f] p-3 text-xs">
                  <div>
                    <p className="text-[#94a3b8]">Spot / Entry</p>
                    <p className="mt-0.5 font-mono-num font-semibold text-[#f1f5f9]">
                      ${formatNumber(oco.currentPrice, 2)}
                    </p>
                    <p className="font-mono-num text-[11px] text-[#94a3b8]">
                      Avg ${formatNumber(oco.entryPrice, 2)}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-[#94a3b8]">Open PnL</p>
                    <p
                      className={cn(
                        "mt-0.5 font-mono-num font-semibold",
                        unrealizedUsdt >= 0 ? "text-[#6ee7b7]" : "text-[#fda4af]"
                      )}
                    >
                      {unrealizedUsdt >= 0 ? "+" : ""}
                      {formatCurrency(unrealizedUsdt)}
                    </p>
                    <p className="font-mono-num text-[11px] text-[#cbd5e1]">
                      {unrealizedPct >= 0 ? "+" : ""}
                      {unrealizedPct.toFixed(2)}%
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-md border border-[#1e293b] bg-[#0c121f] px-3 py-2">
                    <p className="text-[#94a3b8]">LIMIT_MAKER TP</p>
                    <p className="mt-0.5 font-mono-num font-semibold text-[#6ee7b7]">
                      ${formatNumber(oco.takeProfitPrice, 2)}
                    </p>
                  </div>
                  <div className="rounded-md border border-[#1e293b] bg-[#0c121f] px-3 py-2">
                    <p className="text-[#94a3b8]">STOP_LOSS_LIMIT</p>
                    <p className="mt-0.5 font-mono-num font-semibold text-[#fda4af]">
                      ${formatNumber(oco.stopPrice, 2)}
                    </p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Sticky Semantic orders / realized_pnl Ledger Table */}
      <section className="quant-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Wallet className="h-4 w-4 text-[#38bdf8]" aria-hidden="true" />
            <div>
              <h2 className="text-base font-semibold text-[#f1f5f9]">
                SQLAlchemy Execution & Realized PnL Ledger
              </h2>
              <p className="mt-0.5 text-xs text-[#94a3b8]">
                Immutable audit trail across `orders` and `realized_pnl` tables
              </p>
            </div>
          </div>

          <div
            className="inline-flex rounded-lg border border-[#1e293b] bg-[#0c121f] p-0.5"
            role="group"
            aria-label="Filter ledger table"
          >
            {(["ALL", "orders", "realized_pnl"] as const).map((filter) => (
              <button
                key={filter}
                type="button"
                onClick={() => setTableFilter(filter)}
                className={cn(
                  "rounded-md px-2.5 py-1 font-mono-num text-xs font-medium transition-colors cursor-pointer",
                  tableFilter === filter
                    ? "bg-[#1e293b] text-[#f1f5f9]"
                    : "text-[#94a3b8] hover:text-[#f1f5f9]"
                )}
              >
                {filter}
              </button>
            ))}
          </div>
        </div>

        <ResponsiveTable
          caption="SQLAlchemy Execution and Realized PnL Ledger"
          captionId="sql-ledger-caption"
          columns={ledgerColumns}
          rows={filteredRecords}
          getRowKey={(row) => row.id}
        />
      </section>
    </div>
  );
}
