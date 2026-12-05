export type DashboardTab = "overview" | "optimizer" | "ledger" | "risk";

export type DataSourceMode = "live" | "demo";

export type SignalAction = "BUY" | "SELL" | "HOLD";
export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "EXTREME";
export type RiskState = "ACTIVE" | "CIRCUIT_BREAKER_TRIGGERED" | "MANUAL_HALT";

export interface RuntimeStatus {
  is_trading: boolean;
  binance_configured: boolean;
  testnet: boolean;
  gemini_configured: boolean;
  mcp_mounted: boolean;
}

export interface PortfolioKPIs {
  equityUsdt: number;
  dailyPnlUsdt: number;
  dailyPnlPct: number;
  sharpeRatio: number;
  roiPct: number;
  maxDrawdownPct: number;
  winRatePct: number;
  btcPrice: number;
  ethPrice: number;
  solPrice: number;
}

export interface EquityPoint {
  date: string;
  portfolioEquity: number;
  benchmarkEquity: number;
  drawdownPct: number;
}

export interface GeminiSignalAssessment {
  symbol: string;
  interval: string;
  action: SignalAction;
  confidence: number;
  risk_level: RiskLevel;
  suggested_position_pct: number;
  stop_loss_price: number | null;
  take_profit_price: number | null;
  rationale: string;
  key_factors: string[];
  risk_warnings: string[];
  market_regime: string;
  evaluated_at: string;
}

export interface GoldenFiveTimeframeRow {
  symbol: string;
  timeframe: "15m" | "30m" | "1h" | "2h" | "4h";
  price: number;
  ema20: number;
  sma40: number;
  sma80: number;
  sma160: number;
  rsi14: number;
  stochRsiK: number;
  goldenFiveVotes: [number, number];
  signalScore: number;
  signal: SignalAction;
}

export interface WalkForwardParams {
  symbol: string;
  period: "15m" | "30m" | "1h" | "4h";
  initialCapital: number;
  monthlyAddition: number;
  trainRatioPct: number;
  folds: number;
}

export interface WalkForwardFold {
  fold: number;
  windowLabel: string;
  isRoiPct: number;
  oosRoiPct: number;
  isSharpe: number;
  oosSharpe: number;
  oosMaxDrawdownPct: number;
  winRatePct: number;
  bestEmaFast: number;
  bestRsiLower: number;
  stabilityScore: number;
}

export interface WalkForwardCurvePoint {
  step: string;
  inSampleEquity: number;
  oosStitchedEquity: number;
  buyHoldEquity: number;
}

export interface WalkForwardSummary {
  symbol: string;
  period: string;
  isSharpe: number;
  oosSharpe: number;
  parameterStabilityPct: number;
  oosRoiPct: number;
  oosMaxDrawdownPct: number;
  profitFactor: number;
  totalOosTrades: number;
  folds: WalkForwardFold[];
  curve: WalkForwardCurvePoint[];
}

export interface DailyPnlBar {
  day: string;
  realizedPnlUsdt: number;
  feesUsdt: number;
  netPnlUsdt: number;
  tradesCount: number;
}

export interface ActiveOcoOrder {
  orderListId: string;
  symbol: string;
  side: "SELL";
  quantity: number;
  entryPrice: number;
  currentPrice: number;
  takeProfitPrice: number;
  stopPrice: number;
  stopLimitPrice: number;
  trailingDeltaBips: number;
  status: "EXEC_STARTED" | "ALL_DONE";
}

export interface LedgerOrderRecord {
  id: number;
  table: "orders" | "realized_pnl";
  exchange_order_id: string | null;
  order_list_id: string | null;
  symbol: string;
  side: "BUY" | "SELL";
  order_type: string;
  status: string;
  quantity: number;
  price: number;
  usdt_amount: number;
  fee_usdt: number;
  net_pnl_usdt: number | null;
  pnl_pct: number | null;
  trailing_delta_bips: number | null;
  created_at: string;
}

export interface RiskStatusPayload {
  state: RiskState;
  circuit_breaker_tripped: boolean;
  tripped_reason: string | null;
  trading_day: string;
  starting_equity_usdt: number;
  peak_equity_usdt: number;
  current_equity_usdt: number;
  realized_pnl_today_usdt: number;
  drawdown_pct: number;
  max_daily_drawdown_pct: number;
  max_single_position_pct: number;
  max_open_positions: number;
  open_positions_count: number;
  updated_at: string | null;
}

export interface ExchangeMatrixRow {
  exchange: "Binance" | "Bybit" | "OKX" | "Kraken" | "Coinbase";
  ccxtId: string;
  spotStatus: "CONNECTED" | "STANDBY";
  wsLatencyMs: number;
  rateLimitWeight: string;
  makerTakerBps: string;
  ocoSupport: "Native OCO + BIPS" | "Conditional OCO" | "Synthetic Guard";
  allocationPct: number;
}

export interface VarMethodMetrics {
  var_95_pct: number;
  var_95_usdt: number;
  cvar_95_pct: number;
  cvar_95_usdt: number;
  var_99_pct: number;
  var_99_usdt: number;
  cvar_99_pct: number;
  cvar_99_usdt: number;
}

export interface PortfolioDiversificationSummary {
  standalone_var_95_pct: number;
  standalone_var_95_usdt: number;
  diversified_var_95_pct: number;
  diversified_var_95_usdt: number;
  diversification_benefit_pct: number;
  diversification_savings_usdt: number;
}

export interface PortfolioVarSnapshot {
  symbols: string[];
  weights: Record<string, number>;
  portfolio_value_usdt: number;
  horizon_days: number;
  period: string;
  lookback_bars: number;
  observations: number;
  portfolio_volatility_pct: number;
  annualized_volatility_pct: number;
  parametric: VarMethodMetrics;
  historical: VarMethodMetrics;
  diversification: PortfolioDiversificationSummary;
  asset_volatilities_pct: Record<string, number>;
  correlation_matrix: Record<string, Record<string, number>>;
  computed_at: string;
}

export interface DashboardBundle {
  mode: DataSourceMode;
  apiBaseUrl: string;
  runtime: RuntimeStatus;
  kpis: PortfolioKPIs;
  equitySeries: EquityPoint[];
  aiAssessments: Record<string, GeminiSignalAssessment>;
  goldenFiveMatrix: GoldenFiveTimeframeRow[];
  walkForward: WalkForwardSummary;
  dailyPnlBars: DailyPnlBar[];
  activeOcoOrders: ActiveOcoOrder[];
  ledgerRecords: LedgerOrderRecord[];
  riskStatus: RiskStatusPayload;
  portfolioVar: PortfolioVarSnapshot;
  exchanges: ExchangeMatrixRow[];
}
