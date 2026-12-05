import { createInitialDemoBundle } from "./demo-data";
import type {
  DashboardBundle,
  GeminiSignalAssessment,
  LedgerOrderRecord,
  RiskStatusPayload,
  RuntimeStatus,
} from "./types";

const DEFAULT_API_BASE = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  return configured && configured.length > 0 ? configured.replace(/\/+$/, "") : DEFAULT_API_BASE;
}

async function fetchJsonWithTimeout<T>(
  url: string,
  init?: RequestInit,
  timeoutMs = 1500
): Promise<T | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      cache: "no-store",
    });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function loadDashboardBundle(): Promise<DashboardBundle> {
  const apiBaseUrl = getApiBaseUrl();
  const fallback = createInitialDemoBundle(apiBaseUrl);

  const status = await fetchJsonWithTimeout<RuntimeStatus>(`${apiBaseUrl}/api/v1/status`);
  if (!status) {
    return fallback;
  }

  const [riskRes, walletRes, ordersRes] = await Promise.all([
    fetchJsonWithTimeout<RiskStatusPayload>(`${apiBaseUrl}/api/v1/risk/status`),
    fetchJsonWithTimeout<{ records: Array<Record<string, unknown>>; total_usdt: number }>(
      `${apiBaseUrl}/api/v1/wallet`
    ),
    fetchJsonWithTimeout<{ orders: Array<Record<string, unknown>> }>(
      `${apiBaseUrl}/api/v1/ledger/orders?limit=25`
    ),
  ]);

  const mergedLedger: LedgerOrderRecord[] =
    ordersRes?.orders && ordersRes.orders.length > 0
      ? ordersRes.orders.map((order, idx) => ({
          id: Number(order.id ?? idx + 1),
          table: "orders",
          exchange_order_id: (order.exchange_order_id as string | null) ?? null,
          order_list_id: (order.order_list_id as string | null) ?? null,
          symbol: String(order.symbol ?? "BTCUSDT"),
          side: String(order.side ?? "BUY").toUpperCase() === "SELL" ? "SELL" : "BUY",
          order_type: String(order.order_type ?? "MARKET"),
          status: String(order.status ?? "FILLED"),
          quantity: Number(order.quantity ?? 0),
          price: Number(order.price ?? 0),
          usdt_amount: Number(order.usdt_amount ?? 0),
          fee_usdt: Number(order.fee_usdt ?? 0),
          net_pnl_usdt: null,
          pnl_pct: null,
          trailing_delta_bips:
            order.trailing_delta_bips != null ? Number(order.trailing_delta_bips) : null,
          created_at: String(order.created_at ?? new Date().toISOString()),
        }))
      : fallback.ledgerRecords;

  const liveEquity =
    riskRes && riskRes.current_equity_usdt > 0
      ? riskRes.current_equity_usdt
      : walletRes && walletRes.total_usdt > 0
      ? walletRes.total_usdt
      : fallback.kpis.equityUsdt;

  return {
    ...fallback,
    mode: "live",
    apiBaseUrl,
    runtime: status,
    kpis: {
      ...fallback.kpis,
      equityUsdt: liveEquity,
      dailyPnlUsdt: riskRes ? riskRes.realized_pnl_today_usdt : fallback.kpis.dailyPnlUsdt,
      maxDrawdownPct: riskRes ? riskRes.drawdown_pct : fallback.kpis.maxDrawdownPct,
    },
    riskStatus: riskRes ?? fallback.riskStatus,
    ledgerRecords: mergedLedger,
  };
}

export async function requestAiAssessment(
  symbol: string,
  interval = "1h",
  fallbackMap?: Record<string, GeminiSignalAssessment>
): Promise<{ assessment: GeminiSignalAssessment; source: "live" | "demo" }> {
  const apiBaseUrl = getApiBaseUrl();
  const response = await fetchJsonWithTimeout<{ ai_signal?: GeminiSignalAssessment }>(
    `${apiBaseUrl}/api/v1/ai/signal`,
    {
      method: "POST",
      body: JSON.stringify({ symbol, interval, execute: false }),
    },
    4500
  );

  if (response?.ai_signal) {
    return {
      assessment: {
        ...response.ai_signal,
        market_regime: response.ai_signal.market_regime || "LIVE_EVALUATION",
        evaluated_at: new Date().toISOString(),
      },
      source: "live",
    };
  }

  const demo = fallbackMap?.[symbol] ?? Object.values(fallbackMap ?? {})[0];
  return {
    assessment: {
      ...demo,
      evaluated_at: new Date().toISOString(),
    },
    source: "demo",
  };
}

export async function resetCircuitBreakerRemote(
  currentEquityUsdt?: number
): Promise<RiskStatusPayload | null> {
  const apiBaseUrl = getApiBaseUrl();
  return fetchJsonWithTimeout<RiskStatusPayload>(
    `${apiBaseUrl}/api/v1/risk/reset`,
    {
      method: "POST",
      body: JSON.stringify({ current_equity_usdt: currentEquityUsdt }),
    },
    2500
  );
}
