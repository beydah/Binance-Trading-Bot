import { createInitialDemoBundle } from "./demo-data";
import type {
  DashboardBundle,
  GeminiSignalAssessment,
  LedgerOrderRecord,
  PortfolioDiversificationSummary,
  PortfolioVarSnapshot,
  RiskStatusPayload,
  RuntimeStatus,
  VarMethodMetrics,
} from "./types";

const DEFAULT_API_BASE = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  return configured && configured.length > 0 ? configured.replace(/\/+$/, "") : DEFAULT_API_BASE;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toFiniteNumber(value: unknown, defaultValue: number): number {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : defaultValue;
  }
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : defaultValue;
  }
  return defaultValue;
}

function toNonEmptyString(value: unknown, defaultValue: string): string {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : defaultValue;
}

function mapNumericRecord(
  raw: unknown,
  fallback: Record<string, number>
): Record<string, number> {
  if (!isRecord(raw)) {
    return fallback;
  }
  const result: Record<string, number> = {};
  for (const [key, val] of Object.entries(raw)) {
    const num = toFiniteNumber(val, Number.NaN);
    if (Number.isFinite(num)) {
      result[key] = num;
    }
  }
  return Object.keys(result).length > 0 ? result : fallback;
}

function mapVarMethodMetrics(
  raw: unknown,
  fallback: VarMethodMetrics
): VarMethodMetrics {
  if (!isRecord(raw)) {
    return fallback;
  }
  return {
    var_95_pct: toFiniteNumber(raw.var_95_pct, fallback.var_95_pct),
    var_95_usdt: toFiniteNumber(raw.var_95_usdt, fallback.var_95_usdt),
    cvar_95_pct: toFiniteNumber(raw.cvar_95_pct, fallback.cvar_95_pct),
    cvar_95_usdt: toFiniteNumber(raw.cvar_95_usdt, fallback.cvar_95_usdt),
    var_99_pct: toFiniteNumber(raw.var_99_pct, fallback.var_99_pct),
    var_99_usdt: toFiniteNumber(raw.var_99_usdt, fallback.var_99_usdt),
    cvar_99_pct: toFiniteNumber(raw.cvar_99_pct, fallback.cvar_99_pct),
    cvar_99_usdt: toFiniteNumber(raw.cvar_99_usdt, fallback.cvar_99_usdt),
  };
}

function mapDiversification(
  rawDiv: unknown,
  rawRoot: Record<string, unknown>,
  fallback: PortfolioDiversificationSummary
): PortfolioDiversificationSummary {
  const div = isRecord(rawDiv) ? rawDiv : {};
  return {
    standalone_var_95_pct: toFiniteNumber(
      div.standalone_var_95_pct ?? rawRoot.standalone_var_95_pct,
      fallback.standalone_var_95_pct
    ),
    standalone_var_95_usdt: toFiniteNumber(
      div.standalone_var_95_usdt,
      fallback.standalone_var_95_usdt
    ),
    diversified_var_95_pct: toFiniteNumber(
      div.diversified_var_95_pct ?? rawRoot.diversified_var_95_pct,
      fallback.diversified_var_95_pct
    ),
    diversified_var_95_usdt: toFiniteNumber(
      div.diversified_var_95_usdt,
      fallback.diversified_var_95_usdt
    ),
    diversification_benefit_pct: toFiniteNumber(
      div.diversification_benefit_pct ?? rawRoot.diversification_benefit_pct,
      fallback.diversification_benefit_pct
    ),
    diversification_savings_usdt: toFiniteNumber(
      div.diversification_savings_usdt,
      fallback.diversification_savings_usdt
    ),
  };
}

function mapCorrelationMatrix(
  raw: unknown,
  fallback: Record<string, Record<string, number>>
): Record<string, Record<string, number>> {
  if (!isRecord(raw)) {
    return fallback;
  }
  const matrix: Record<string, Record<string, number>> = {};
  for (const [rowSym, rowVal] of Object.entries(raw)) {
    if (!isRecord(rowVal)) {
      continue;
    }
    const rowMap: Record<string, number> = {};
    for (const [colSym, cellVal] of Object.entries(rowVal)) {
      rowMap[colSym] = toFiniteNumber(cellVal, rowSym === colSym ? 1.0 : 0.0);
    }
    if (Object.keys(rowMap).length > 0) {
      matrix[rowSym] = rowMap;
    }
  }
  return Object.keys(matrix).length > 0 ? matrix : fallback;
}

/** Map a remote `GET /api/v1/risk/var` payload into a complete `PortfolioVarSnapshot`. */
export function mapRemotePortfolioVar(
  raw: unknown,
  fallback: PortfolioVarSnapshot
): PortfolioVarSnapshot {
  if (!isRecord(raw)) {
    return fallback;
  }

  const rawSymbols = Array.isArray(raw.symbols)
    ? raw.symbols
        .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
        .map((item) => item.trim().toUpperCase())
    : [];

  return {
    symbols: rawSymbols.length > 0 ? rawSymbols : fallback.symbols,
    weights: mapNumericRecord(raw.weights, fallback.weights),
    portfolio_value_usdt: toFiniteNumber(raw.portfolio_value_usdt, fallback.portfolio_value_usdt),
    horizon_days: toFiniteNumber(raw.horizon_days, fallback.horizon_days),
    period: toNonEmptyString(raw.period, fallback.period),
    lookback_bars: toFiniteNumber(raw.lookback_bars, fallback.lookback_bars),
    observations: toFiniteNumber(raw.observations, fallback.observations),
    portfolio_volatility_pct: toFiniteNumber(
      raw.portfolio_volatility_pct,
      fallback.portfolio_volatility_pct
    ),
    annualized_volatility_pct: toFiniteNumber(
      raw.annualized_volatility_pct,
      fallback.annualized_volatility_pct
    ),
    parametric: mapVarMethodMetrics(raw.parametric, fallback.parametric),
    historical: mapVarMethodMetrics(raw.historical, fallback.historical),
    diversification: mapDiversification(raw.diversification, raw, fallback.diversification),
    asset_volatilities_pct: mapNumericRecord(
      raw.asset_volatilities_pct,
      fallback.asset_volatilities_pct
    ),
    correlation_matrix: mapCorrelationMatrix(raw.correlation_matrix, fallback.correlation_matrix),
    computed_at: toNonEmptyString(raw.computed_at, fallback.computed_at),
  };
}

async function fetchJsonWithTimeout<T>(
  url: string,
  init?: RequestInit,
  timeoutMs = 1500
): Promise<T | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const apiKey = process.env.NEXT_PUBLIC_API_KEY?.trim();
  try {
    const res = await fetch(url, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(apiKey ? { "X-API-Key": apiKey } : {}),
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

  const [riskRes, walletRes, ordersRes, portfolioVarRes] = await Promise.all([
    fetchJsonWithTimeout<RiskStatusPayload>(`${apiBaseUrl}/api/v1/risk/status`),
    fetchJsonWithTimeout<{ records: Array<Record<string, unknown>>; total_usdt: number }>(
      `${apiBaseUrl}/api/v1/wallet`
    ),
    fetchJsonWithTimeout<{ orders: Array<Record<string, unknown>> }>(
      `${apiBaseUrl}/api/v1/ledger/orders?limit=25`
    ),
    fetchJsonWithTimeout<Record<string, unknown>>(`${apiBaseUrl}/api/v1/risk/var`),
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
    portfolioVar: mapRemotePortfolioVar(portfolioVarRes, fallback.portfolioVar),
    ledgerRecords: mergedLedger,
  };
}

/** Fetch a live portfolio VaR snapshot for the given symbols and portfolio value. */
export async function fetchLivePortfolioVar(
  symbols?: string[],
  portfolioValueUsdt?: number
): Promise<PortfolioVarSnapshot | null> {
  const apiBaseUrl = getApiBaseUrl();
  const params = new URLSearchParams();

  if (symbols && symbols.length > 0) {
    for (const sym of symbols) {
      const normalized = sym.trim().toUpperCase();
      if (normalized) {
        params.append("symbols", normalized);
      }
    }
  }
  if (
    typeof portfolioValueUsdt === "number" &&
    Number.isFinite(portfolioValueUsdt) &&
    portfolioValueUsdt > 0
  ) {
    params.set("portfolio_value_usdt", String(portfolioValueUsdt));
  }

  const query = params.toString();
  const url = `${apiBaseUrl}/api/v1/risk/var${query ? `?${query}` : ""}`;
  const raw = await fetchJsonWithTimeout<Record<string, unknown>>(url, undefined, 2500);
  if (!raw) {
    return null;
  }

  const fallback = createInitialDemoBundle(apiBaseUrl).portfolioVar;
  return mapRemotePortfolioVar(raw, fallback);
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
