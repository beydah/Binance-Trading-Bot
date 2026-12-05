import type {
  ActiveOcoOrder,
  DailyPnlBar,
  DashboardBundle,
  EquityPoint,
  ExchangeMatrixRow,
  GeminiSignalAssessment,
  GoldenFiveTimeframeRow,
  LedgerOrderRecord,
  PortfolioVarSnapshot,
  RiskStatusPayload,
  WalkForwardCurvePoint,
  WalkForwardFold,
  WalkForwardParams,
  WalkForwardSummary,
} from "./types";

const BASE_EQUITY_SERIES: EquityPoint[] = [
  { date: "Nov 05", portfolioEquity: 24200, benchmarkEquity: 24200, drawdownPct: 0.0 },
  { date: "Nov 08", portfolioEquity: 24890, benchmarkEquity: 24510, drawdownPct: 0.42 },
  { date: "Nov 11", portfolioEquity: 25410, benchmarkEquity: 24320, drawdownPct: 0.85 },
  { date: "Nov 14", portfolioEquity: 25120, benchmarkEquity: 24080, drawdownPct: 1.14 },
  { date: "Nov 17", portfolioEquity: 26340, benchmarkEquity: 24950, drawdownPct: 0.35 },
  { date: "Nov 20", portfolioEquity: 27180, benchmarkEquity: 25410, drawdownPct: 0.18 },
  { date: "Nov 23", portfolioEquity: 26890, benchmarkEquity: 25190, drawdownPct: 1.07 },
  { date: "Nov 26", portfolioEquity: 27940, benchmarkEquity: 25880, drawdownPct: 0.24 },
  { date: "Nov 29", portfolioEquity: 28620, benchmarkEquity: 26140, drawdownPct: 0.15 },
  { date: "Dec 01", portfolioEquity: 29480, benchmarkEquity: 26720, drawdownPct: 0.41 },
  { date: "Dec 03", portfolioEquity: 30190, benchmarkEquity: 27110, drawdownPct: 0.22 },
  { date: "Dec 04", portfolioEquity: 30842.5, benchmarkEquity: 27460, drawdownPct: 0.48 },
];

const INITIAL_AI_ASSESSMENTS: Record<string, GeminiSignalAssessment> = {
  BTCUSDT: {
    symbol: "BTCUSDT",
    interval: "1h",
    action: "BUY",
    confidence: 0.84,
    risk_level: "MEDIUM",
    suggested_position_pct: 14.5,
    stop_loss_price: 94180.0,
    take_profit_price: 101850.0,
    rationale:
      "EMA20 maintains clean positive slope above SMA40/SMA80/SMA160 stack across 1h and 4h frames while StochRSI resets out of neutral without structural breakdown.",
    key_factors: [
      "Golden-Five composite score +4 on 1h and +5 on 4h confirmation",
      "Spot price holds +2.41% above EMA20 dynamic support ($94,540)",
      "RSI(14) at 58.4 leaves runway below overbought exhaustion threshold",
    ],
    risk_warnings: [
      "Intraday funding spread elevated near psychological $98k resistance",
      "Enforce Spot OCO with 150 BIPS trailing stop delta",
    ],
    market_regime: "TRENDING_BULLISH",
    evaluated_at: "2026-12-04T14:10:00Z",
  },
  ETHUSDT: {
    symbol: "ETHUSDT",
    interval: "1h",
    action: "BUY",
    confidence: 0.78,
    risk_level: "MEDIUM",
    suggested_position_pct: 11.0,
    stop_loss_price: 3560.0,
    take_profit_price: 3920.0,
    rationale:
      "ETHUSDT reclaims SMA40 with synchronized Golden Cross alignment and improving relative volume against BTC spot pairs.",
    key_factors: [
      "EMA20 > SMA40 > SMA80 bullish stack on 1h & 2h timeframes",
      "StochRSI %K crossed upward at 42.8",
      "ATR volatility ratio compressed inside lower quartile",
    ],
    risk_warnings: [
      "Watch 15m mean-reversion wicks around $3,740 liquidity pocket",
    ],
    market_regime: "EXPANSION_ACCUMULATION",
    evaluated_at: "2026-12-04T14:10:00Z",
  },
  SOLUSDT: {
    symbol: "SOLUSDT",
    interval: "1h",
    action: "HOLD",
    confidence: 0.63,
    risk_level: "HIGH",
    suggested_position_pct: 0.0,
    stop_loss_price: 214.5,
    take_profit_price: 244.0,
    rationale:
      "Short-term momentum diverges between 15m distribution and 4h trend continuation; waiting for StochRSI compression before sizing new spot exposure.",
    key_factors: [
      "4h Golden-Five remains constructive (+3) above SMA80",
      "15m and 30m RSI(14) cooled from 74.1 to 51.2",
    ],
    risk_warnings: [
      "Elevated 1h ATR expansion warrants 0% incremental DCA until regime stabilizes",
      "Existing position guarded via active OCO trailing delta 175 BIPS",
    ],
    market_regime: "HIGH_VOL_CONSOLIDATION",
    evaluated_at: "2026-12-04T14:10:00Z",
  },
  BNBUSDT: {
    symbol: "BNBUSDT",
    interval: "1h",
    action: "HOLD",
    confidence: 0.68,
    risk_level: "LOW",
    suggested_position_pct: 5.0,
    stop_loss_price: 682.0,
    take_profit_price: 742.0,
    rationale:
      "Low realized volatility range with flat SMA40/SMA80 convergence; maintain existing inventory and collect range stability.",
    key_factors: [
      "Drawdown volatility minimal across 30m-4h frames",
      "RSI(14) balanced at 52.9 with neutral orderbook skew",
    ],
    risk_warnings: ["Low directional conviction until breakout above $722"],
    market_regime: "LOW_VOL_RANGE",
    evaluated_at: "2026-12-04T14:10:00Z",
  },
  AVAXUSDT: {
    symbol: "AVAXUSDT",
    interval: "1h",
    action: "SELL",
    confidence: 0.74,
    risk_level: "HIGH",
    suggested_position_pct: 0.0,
    stop_loss_price: 46.8,
    take_profit_price: 41.2,
    rationale:
      "Price slipped below EMA20 and SMA40 on rising sell-side taker flow with StochRSI rolling down on 30m and 1h.",
    key_factors: [
      "Golden-Five score turned -3 on 15m and -2 on 1h",
      "1h close rejected at SMA40 resistance ($46.15)",
    ],
    risk_warnings: [
      "Exit remaining unhedged spot exposure or tighten trailing stop",
    ],
    market_regime: "MEAN_REVERSION_DOWNSWING",
    evaluated_at: "2026-12-04T14:10:00Z",
  },
};

const INITIAL_GOLDEN_FIVE_MATRIX: GoldenFiveTimeframeRow[] = [
  {
    symbol: "BTCUSDT",
    timeframe: "15m",
    price: 96840.25,
    ema20: 96610.4,
    sma40: 96320.1,
    sma80: 95840.8,
    sma160: 94990.0,
    rsi14: 61.2,
    stochRsiK: 68.4,
    goldenFiveVotes: [4, 0],
    signalScore: 4,
    signal: "BUY",
  },
  {
    symbol: "BTCUSDT",
    timeframe: "30m",
    price: 96840.25,
    ema20: 96410.0,
    sma40: 96080.5,
    sma80: 95490.2,
    sma160: 94610.7,
    rsi14: 59.8,
    stochRsiK: 64.1,
    goldenFiveVotes: [4, 0],
    signalScore: 4,
    signal: "BUY",
  },
  {
    symbol: "BTCUSDT",
    timeframe: "1h",
    price: 96840.25,
    ema20: 95980.15,
    sma40: 95410.3,
    sma80: 94820.9,
    sma160: 93890.4,
    rsi14: 58.4,
    stochRsiK: 57.9,
    goldenFiveVotes: [5, 0],
    signalScore: 5,
    signal: "BUY",
  },
  {
    symbol: "BTCUSDT",
    timeframe: "2h",
    price: 96840.25,
    ema20: 95520.8,
    sma40: 94890.6,
    sma80: 94110.2,
    sma160: 92980.5,
    rsi14: 56.9,
    stochRsiK: 53.2,
    goldenFiveVotes: [4, 1],
    signalScore: 3,
    signal: "BUY",
  },
  {
    symbol: "BTCUSDT",
    timeframe: "4h",
    price: 96840.25,
    ema20: 94940.0,
    sma40: 94120.4,
    sma80: 93260.1,
    sma160: 91740.8,
    rsi14: 60.4,
    stochRsiK: 62.7,
    goldenFiveVotes: [5, 0],
    signalScore: 5,
    signal: "BUY",
  },
  {
    symbol: "ETHUSDT",
    timeframe: "1h",
    price: 3718.6,
    ema20: 3684.2,
    sma40: 3648.9,
    sma80: 3592.1,
    sma160: 3510.4,
    rsi14: 57.1,
    stochRsiK: 49.5,
    goldenFiveVotes: [4, 0],
    signalScore: 4,
    signal: "BUY",
  },
  {
    symbol: "SOLUSDT",
    timeframe: "1h",
    price: 229.45,
    ema20: 230.1,
    sma40: 228.4,
    sma80: 224.8,
    sma160: 218.2,
    rsi14: 51.2,
    stochRsiK: 38.6,
    goldenFiveVotes: [2, 2],
    signalScore: 0,
    signal: "HOLD",
  },
  {
    symbol: "AVAXUSDT",
    timeframe: "1h",
    price: 44.82,
    ema20: 45.65,
    sma40: 46.15,
    sma80: 46.9,
    sma160: 45.3,
    rsi14: 39.4,
    stochRsiK: 21.8,
    goldenFiveVotes: [1, 4],
    signalScore: -3,
    signal: "SELL",
  },
];

export function runWalkForwardSweep(params: WalkForwardParams): WalkForwardSummary {
  const symbolFactorMap: Record<string, number> = {
    BTCUSDT: 1.0,
    ETHUSDT: 1.12,
    SOLUSDT: 1.28,
    BNBUSDT: 0.88,
    AVAXUSDT: 1.18,
  };
  const periodFactorMap: Record<string, number> = {
    "15m": 0.92,
    "30m": 0.97,
    "1h": 1.05,
    "4h": 1.14,
  };

  const symMult = symbolFactorMap[params.symbol] ?? 1.0;
  const perMult = periodFactorMap[params.period] ?? 1.0;
  const trainRatioOffset = (params.trainRatioPct - 70) * 0.012;
  const foldCount = Math.max(4, Math.min(8, params.folds));

  const folds: WalkForwardFold[] = [];
  const curve: WalkForwardCurvePoint[] = [];

  let isEq = params.initialCapital;
  let oosEq = params.initialCapital;
  let bhEq = params.initialCapital;

  curve.push({
    step: "Start",
    inSampleEquity: Number(isEq.toFixed(2)),
    oosStitchedEquity: Number(oosEq.toFixed(2)),
    buyHoldEquity: Number(bhEq.toFixed(2)),
  });

  const foldWindows = [
    "Jan–Feb",
    "Mar–Apr",
    "May–Jun",
    "Jul–Aug",
    "Sep–Oct",
    "Nov–Dec",
    "Q1 Ext",
    "Q2 Ext",
  ];

  for (let i = 0; i < foldCount; i++) {
    const wave = Math.sin((i + 1) * 1.15) * 0.8 + Math.cos(i * 0.9) * 0.4;
    const isRoi = Number(((6.8 + wave * 2.1) * symMult * perMult).toFixed(2));
    const oosRoi = Number(
      ((5.2 + wave * 1.9 - Math.abs(trainRatioOffset) * 14) * symMult * perMult).toFixed(2)
    );
    const isSharpe = Number((1.95 + wave * 0.25 + (perMult - 1) * 0.6).toFixed(2));
    const oosSharpe = Number(
      Math.max(0.85, isSharpe - 0.28 - Math.abs(trainRatioOffset) * 1.4).toFixed(2)
    );
    const oosDd = Number(Math.max(1.8, (4.1 - wave * 0.9) * symMult).toFixed(2));
    const winRate = Number(Math.min(78, Math.max(52, 61.5 + wave * 4.5)).toFixed(1));
    const emaFast = 18 + ((i * 2) % 6);
    const rsiLower = 32 + ((i * 3) % 7);
    const stability = Number(
      Math.min(97, Math.max(76, 91.5 - Math.abs(isSharpe - oosSharpe) * 16)).toFixed(1)
    );

    folds.push({
      fold: i + 1,
      windowLabel: foldWindows[i] ?? `Fold ${i + 1}`,
      isRoiPct: isRoi,
      oosRoiPct: oosRoi,
      isSharpe,
      oosSharpe,
      oosMaxDrawdownPct: oosDd,
      winRatePct: winRate,
      bestEmaFast: emaFast,
      bestRsiLower: rsiLower,
      stabilityScore: stability,
    });

    isEq = isEq * (1 + isRoi / 100) + params.monthlyAddition * 1.5;
    oosEq = oosEq * (1 + oosRoi / 100) + params.monthlyAddition * 1.5;
    bhEq = bhEq * (1 + (oosRoi * 0.72) / 100) + params.monthlyAddition * 1.5;

    curve.push({
      step: `F${i + 1} (${foldWindows[i] ?? i + 1})`,
      inSampleEquity: Number(isEq.toFixed(2)),
      oosStitchedEquity: Number(oosEq.toFixed(2)),
      buyHoldEquity: Number(bhEq.toFixed(2)),
    });
  }

  const totalInvested = params.initialCapital + params.monthlyAddition * 1.5 * foldCount;
  const oosRoiPct = Number((((oosEq - totalInvested) / totalInvested) * 100).toFixed(2));
  const avgIsSharpe = Number(
    (folds.reduce((sum, f) => sum + f.isSharpe, 0) / folds.length).toFixed(2)
  );
  const avgOosSharpe = Number(
    (folds.reduce((sum, f) => sum + f.oosSharpe, 0) / folds.length).toFixed(2)
  );
  const avgStability = Number(
    (folds.reduce((sum, f) => sum + f.stabilityScore, 0) / folds.length).toFixed(1)
  );
  const maxOosDd = Number(Math.max(...folds.map((f) => f.oosMaxDrawdownPct)).toFixed(2));

  return {
    symbol: params.symbol,
    period: params.period,
    isSharpe: avgIsSharpe,
    oosSharpe: avgOosSharpe,
    parameterStabilityPct: avgStability,
    oosRoiPct,
    oosMaxDrawdownPct: maxOosDd,
    profitFactor: Number((1.68 + (avgOosSharpe - 1.2) * 0.45).toFixed(2)),
    totalOosTrades: foldCount * 19,
    folds,
    curve,
  };
}

const INITIAL_DAILY_PNL_BARS: DailyPnlBar[] = [
  { day: "Nov 25", realizedPnlUsdt: 312.4, feesUsdt: 14.2, netPnlUsdt: 298.2, tradesCount: 5 },
  { day: "Nov 26", realizedPnlUsdt: 486.9, feesUsdt: 19.6, netPnlUsdt: 467.3, tradesCount: 7 },
  { day: "Nov 27", realizedPnlUsdt: -128.5, feesUsdt: 11.4, netPnlUsdt: -139.9, tradesCount: 4 },
  { day: "Nov 28", realizedPnlUsdt: 264.1, feesUsdt: 12.8, netPnlUsdt: 251.3, tradesCount: 5 },
  { day: "Nov 29", realizedPnlUsdt: 541.8, feesUsdt: 21.1, netPnlUsdt: 520.7, tradesCount: 8 },
  { day: "Nov 30", realizedPnlUsdt: -84.2, feesUsdt: 9.7, netPnlUsdt: -93.9, tradesCount: 3 },
  { day: "Dec 01", realizedPnlUsdt: 392.6, feesUsdt: 16.5, netPnlUsdt: 376.1, tradesCount: 6 },
  { day: "Dec 02", realizedPnlUsdt: 418.0, feesUsdt: 17.9, netPnlUsdt: 400.1, tradesCount: 6 },
  { day: "Dec 03", realizedPnlUsdt: 615.3, feesUsdt: 22.4, netPnlUsdt: 592.9, tradesCount: 9 },
  { day: "Dec 04", realizedPnlUsdt: 428.7, feesUsdt: 15.8, netPnlUsdt: 412.9, tradesCount: 5 },
];

const INITIAL_ACTIVE_OCO_ORDERS: ActiveOcoOrder[] = [
  {
    orderListId: "OCO-9841201",
    symbol: "BTCUSDT",
    side: "SELL",
    quantity: 0.085,
    entryPrice: 94210.0,
    currentPrice: 96840.25,
    takeProfitPrice: 101850.0,
    stopPrice: 94180.0,
    stopLimitPrice: 93950.0,
    trailingDeltaBips: 150,
    status: "EXEC_STARTED",
  },
  {
    orderListId: "OCO-9841248",
    symbol: "ETHUSDT",
    side: "SELL",
    quantity: 1.65,
    entryPrice: 3594.0,
    currentPrice: 3718.6,
    takeProfitPrice: 3920.0,
    stopPrice: 3560.0,
    stopLimitPrice: 3545.0,
    trailingDeltaBips: 160,
    status: "EXEC_STARTED",
  },
  {
    orderListId: "OCO-9841290",
    symbol: "SOLUSDT",
    side: "SELL",
    quantity: 18.4,
    entryPrice: 221.8,
    currentPrice: 229.45,
    takeProfitPrice: 244.0,
    stopPrice: 214.5,
    stopLimitPrice: 213.4,
    trailingDeltaBips: 175,
    status: "EXEC_STARTED",
  },
];

const INITIAL_LEDGER_RECORDS: LedgerOrderRecord[] = [
  {
    id: 418,
    table: "realized_pnl",
    exchange_order_id: "BN-77410291",
    order_list_id: "OCO-9841180",
    symbol: "BTCUSDT",
    side: "SELL",
    order_type: "LIMIT_MAKER",
    status: "FILLED",
    quantity: 0.065,
    price: 96520.0,
    usdt_amount: 6273.8,
    fee_usdt: 6.27,
    net_pnl_usdt: 284.15,
    pnl_pct: 4.74,
    trailing_delta_bips: 150,
    created_at: "2026-12-04T13:42:10Z",
  },
  {
    id: 417,
    table: "orders",
    exchange_order_id: "BN-77410105",
    order_list_id: "OCO-9841201",
    symbol: "BTCUSDT",
    side: "BUY",
    order_type: "MARKET",
    status: "FILLED",
    quantity: 0.085,
    price: 94210.0,
    usdt_amount: 8007.85,
    fee_usdt: 8.01,
    net_pnl_usdt: null,
    pnl_pct: null,
    trailing_delta_bips: 150,
    created_at: "2026-12-04T11:15:44Z",
  },
  {
    id: 416,
    table: "realized_pnl",
    exchange_order_id: "BN-77409842",
    order_list_id: "OCO-9841122",
    symbol: "ETHUSDT",
    side: "SELL",
    order_type: "LIMIT_MAKER",
    status: "FILLED",
    quantity: 1.4,
    price: 3704.5,
    usdt_amount: 5186.3,
    fee_usdt: 5.19,
    net_pnl_usdt: 162.8,
    pnl_pct: 3.24,
    trailing_delta_bips: 160,
    created_at: "2026-12-04T09:05:18Z",
  },
  {
    id: 415,
    table: "realized_pnl",
    exchange_order_id: "BN-77409110",
    order_list_id: null,
    symbol: "AVAXUSDT",
    side: "SELL",
    order_type: "STOP_LOSS_LIMIT",
    status: "FILLED",
    quantity: 42.0,
    price: 45.1,
    usdt_amount: 1894.2,
    fee_usdt: 1.89,
    net_pnl_usdt: -34.05,
    pnl_pct: -1.76,
    trailing_delta_bips: 180,
    created_at: "2026-12-04T06:28:51Z",
  },
  {
    id: 414,
    table: "orders",
    exchange_order_id: "BN-77408804",
    order_list_id: "OCO-9841248",
    symbol: "ETHUSDT",
    side: "BUY",
    order_type: "MARKET",
    status: "FILLED",
    quantity: 1.65,
    price: 3594.0,
    usdt_amount: 5930.1,
    fee_usdt: 5.93,
    net_pnl_usdt: null,
    pnl_pct: null,
    trailing_delta_bips: 160,
    created_at: "2026-12-03T22:47:12Z",
  },
  {
    id: 413,
    table: "realized_pnl",
    exchange_order_id: "BN-77408319",
    order_list_id: "OCO-9840988",
    symbol: "SOLUSDT",
    side: "SELL",
    order_type: "LIMIT_MAKER",
    status: "FILLED",
    quantity: 22.0,
    price: 231.4,
    usdt_amount: 5090.8,
    fee_usdt: 5.09,
    net_pnl_usdt: 214.6,
    pnl_pct: 4.4,
    trailing_delta_bips: 175,
    created_at: "2026-12-03T18:19:03Z",
  },
  {
    id: 412,
    table: "orders",
    exchange_order_id: "BN-77407921",
    order_list_id: "OCO-9841290",
    symbol: "SOLUSDT",
    side: "BUY",
    order_type: "MARKET",
    status: "FILLED",
    quantity: 18.4,
    price: 221.8,
    usdt_amount: 4081.12,
    fee_usdt: 4.08,
    net_pnl_usdt: null,
    pnl_pct: null,
    trailing_delta_bips: 175,
    created_at: "2026-12-03T14:51:39Z",
  },
];

const INITIAL_RISK_STATUS: RiskStatusPayload = {
  state: "ACTIVE",
  circuit_breaker_tripped: false,
  tripped_reason: null,
  trading_day: "2026-12-04",
  starting_equity_usdt: 30429.6,
  peak_equity_usdt: 30992.4,
  current_equity_usdt: 30842.5,
  realized_pnl_today_usdt: 412.9,
  drawdown_pct: 0.48,
  max_daily_drawdown_pct: 5.0,
  max_single_position_pct: 25.0,
  max_open_positions: 5,
  open_positions_count: 3,
  updated_at: "2026-12-04T14:12:00Z",
};

const INITIAL_EXCHANGES: ExchangeMatrixRow[] = [
  {
    exchange: "Binance",
    ccxtId: "binance",
    spotStatus: "CONNECTED",
    wsLatencyMs: 18,
    rateLimitWeight: "140 / 6000",
    makerTakerBps: "7.5 / 7.5",
    ocoSupport: "Native OCO + BIPS",
    allocationPct: 68.0,
  },
  {
    exchange: "Bybit",
    ccxtId: "bybit",
    spotStatus: "CONNECTED",
    wsLatencyMs: 26,
    rateLimitWeight: "42 / 600",
    makerTakerBps: "10.0 / 10.0",
    ocoSupport: "Conditional OCO",
    allocationPct: 14.0,
  },
  {
    exchange: "OKX",
    ccxtId: "okx",
    spotStatus: "CONNECTED",
    wsLatencyMs: 31,
    rateLimitWeight: "18 / 60",
    makerTakerBps: "8.0 / 10.0",
    ocoSupport: "Native OCO + BIPS",
    allocationPct: 10.0,
  },
  {
    exchange: "Kraken",
    ccxtId: "kraken",
    spotStatus: "STANDBY",
    wsLatencyMs: 49,
    rateLimitWeight: "4 / 20",
    makerTakerBps: "16.0 / 26.0",
    ocoSupport: "Synthetic Guard",
    allocationPct: 5.0,
  },
  {
    exchange: "Coinbase",
    ccxtId: "coinbaseexchange",
    spotStatus: "STANDBY",
    wsLatencyMs: 44,
    rateLimitWeight: "6 / 30",
    makerTakerBps: "40.0 / 60.0",
    ocoSupport: "Synthetic Guard",
    allocationPct: 3.0,
  },
];

const INITIAL_PORTFOLIO_VAR: PortfolioVarSnapshot = {
  symbols: ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
  weights: {
    BTCUSDT: 0.333333,
    ETHUSDT: 0.333333,
    SOLUSDT: 0.333334,
  },
  portfolio_value_usdt: 30842.5,
  horizon_days: 1,
  period: "1d",
  lookback_bars: 180,
  observations: 179,
  portfolio_volatility_pct: 2.86,
  annualized_volatility_pct: 54.64,
  parametric: {
    var_95_pct: 4.7043,
    var_95_usdt: 1450.92,
    cvar_95_pct: 5.8994,
    cvar_95_usdt: 1819.52,
    var_99_pct: 6.6534,
    var_99_usdt: 2052.08,
    cvar_99_pct: 7.6225,
    cvar_99_usdt: 2350.97,
  },
  historical: {
    var_95_pct: 4.92,
    var_95_usdt: 1517.45,
    cvar_95_pct: 6.24,
    cvar_95_usdt: 1924.57,
    var_99_pct: 7.15,
    var_99_usdt: 2205.24,
    cvar_99_pct: 8.31,
    cvar_99_usdt: 2563.01,
  },
  diversification: {
    standalone_var_95_pct: 5.3293,
    standalone_var_95_usdt: 1643.69,
    diversified_var_95_pct: 4.7043,
    diversified_var_95_usdt: 1450.92,
    diversification_benefit_pct: 11.7276,
    diversification_savings_usdt: 192.77,
  },
  asset_volatilities_pct: {
    BTCUSDT: 2.35,
    ETHUSDT: 3.12,
    SOLUSDT: 4.25,
  },
  correlation_matrix: {
    BTCUSDT: { BTCUSDT: 1.0, ETHUSDT: 0.81, SOLUSDT: 0.72 },
    ETHUSDT: { BTCUSDT: 0.81, ETHUSDT: 1.0, SOLUSDT: 0.78 },
    SOLUSDT: { BTCUSDT: 0.72, ETHUSDT: 0.78, SOLUSDT: 1.0 },
  },
  computed_at: "2026-12-04T14:12:00Z",
};

export function createInitialDemoBundle(apiBaseUrl: string): DashboardBundle {
  return {
    mode: "demo",
    apiBaseUrl,
    runtime: {
      is_trading: true,
      binance_configured: false,
      testnet: true,
      gemini_configured: true,
      mcp_mounted: true,
    },
    kpis: {
      equityUsdt: 30842.5,
      dailyPnlUsdt: 412.9,
      dailyPnlPct: 1.36,
      sharpeRatio: 2.18,
      roiPct: 27.45,
      maxDrawdownPct: 1.84,
      winRatePct: 68.4,
      btcPrice: 96840.25,
      ethPrice: 3718.6,
      solPrice: 229.45,
    },
    equitySeries: BASE_EQUITY_SERIES,
    aiAssessments: INITIAL_AI_ASSESSMENTS,
    goldenFiveMatrix: INITIAL_GOLDEN_FIVE_MATRIX,
    walkForward: runWalkForwardSweep({
      symbol: "BTCUSDT",
      period: "4h",
      initialCapital: 1000,
      monthlyAddition: 100,
      trainRatioPct: 70,
      folds: 6,
    }),
    dailyPnlBars: INITIAL_DAILY_PNL_BARS,
    activeOcoOrders: INITIAL_ACTIVE_OCO_ORDERS,
    ledgerRecords: INITIAL_LEDGER_RECORDS,
    riskStatus: INITIAL_RISK_STATUS,
    portfolioVar: INITIAL_PORTFOLIO_VAR,
    exchanges: INITIAL_EXCHANGES,
  };
}

export function simulateLiveTick(
  current: DashboardBundle,
  tickStep: number
): DashboardBundle {
  const btcDelta = Math.sin(tickStep * 1.37) * 285 + Math.cos(tickStep * 0.71) * 140;
  const ethDelta = Math.sin(tickStep * 1.19) * 14.5 + Math.cos(tickStep * 0.83) * 7.2;
  const solDelta = Math.sin(tickStep * 1.53) * 1.35 + Math.cos(tickStep * 0.67) * 0.75;

  const nextBtc = Number(Math.max(82000, current.kpis.btcPrice + btcDelta).toFixed(2));
  const nextEth = Number(Math.max(2800, current.kpis.ethPrice + ethDelta).toFixed(2));
  const nextSol = Number(Math.max(150, current.kpis.solPrice + solDelta).toFixed(2));

  const equityShift = Number((btcDelta * 0.42 + ethDelta * 1.9 + solDelta * 11.5).toFixed(2));
  const nextEquity = Number(Math.max(24000, current.kpis.equityUsdt + equityShift).toFixed(2));
  const nextDailyPnl = Number((current.kpis.dailyPnlUsdt + equityShift).toFixed(2));
  const nextDailyPct = Number(
    ((nextDailyPnl / current.riskStatus.starting_equity_usdt) * 100).toFixed(2)
  );
  const nextRoi = Number((((nextEquity - 24200) / 24200) * 100).toFixed(2));
  const nextPeak = Math.max(current.riskStatus.peak_equity_usdt, nextEquity);
  const nextDd =
    nextPeak > 0
      ? Number(Math.max(0, ((nextPeak - nextEquity) / nextPeak) * 100).toFixed(2))
      : 0;
  const nextSharpe = Number(
    Math.max(0.8, Math.min(3.2, current.kpis.sharpeRatio + equityShift * 0.00018)).toFixed(2)
  );

  const nextMatrix = current.goldenFiveMatrix.map((row) => {
    const newPrice =
      row.symbol === "BTCUSDT"
        ? nextBtc
        : row.symbol === "ETHUSDT"
        ? nextEth
        : row.symbol === "SOLUSDT"
        ? nextSol
        : row.price;
    const rsiShift = Math.sin(tickStep + row.ema20) * 1.4;
    const nextRsi = Number(Math.min(82, Math.max(24, row.rsi14 + rsiShift)).toFixed(1));
    const nextStoch = Number(Math.min(94, Math.max(10, row.stochRsiK + rsiShift * 2.1)).toFixed(1));
    return {
      ...row,
      price: newPrice,
      rsi14: nextRsi,
      stochRsiK: nextStoch,
    };
  });

  const nextOco = current.activeOcoOrders.map((oco) => ({
    ...oco,
    currentPrice:
      oco.symbol === "BTCUSDT"
        ? nextBtc
        : oco.symbol === "ETHUSDT"
        ? nextEth
        : oco.symbol === "SOLUSDT"
        ? nextSol
        : oco.currentPrice,
  }));

  const nextSeries = current.equitySeries.map((pt, idx) =>
    idx === current.equitySeries.length - 1
      ? { ...pt, portfolioEquity: nextEquity, drawdownPct: nextDd }
      : pt
  );

  const nextExchanges = current.exchanges.map((ex, idx) => ({
    ...ex,
    wsLatencyMs: Math.max(
      11,
      Math.round(ex.wsLatencyMs + Math.sin(tickStep + idx * 1.7) * 4)
    ),
  }));

  return {
    ...current,
    kpis: {
      ...current.kpis,
      equityUsdt: nextEquity,
      dailyPnlUsdt: nextDailyPnl,
      dailyPnlPct: nextDailyPct,
      sharpeRatio: nextSharpe,
      roiPct: nextRoi,
      maxDrawdownPct: Math.max(current.kpis.maxDrawdownPct, nextDd),
      btcPrice: nextBtc,
      ethPrice: nextEth,
      solPrice: nextSol,
    },
    equitySeries: nextSeries,
    goldenFiveMatrix: nextMatrix,
    activeOcoOrders: nextOco,
    riskStatus: {
      ...current.riskStatus,
      peak_equity_usdt: nextPeak,
      current_equity_usdt: nextEquity,
      realized_pnl_today_usdt: nextDailyPnl,
      drawdown_pct: nextDd,
    },
    portfolioVar: {
      ...current.portfolioVar,
      portfolio_value_usdt: nextEquity,
      parametric: {
        ...current.portfolioVar.parametric,
        var_95_usdt: Number(((nextEquity * current.portfolioVar.parametric.var_95_pct) / 100).toFixed(2)),
        cvar_95_usdt: Number(((nextEquity * current.portfolioVar.parametric.cvar_95_pct) / 100).toFixed(2)),
        var_99_usdt: Number(((nextEquity * current.portfolioVar.parametric.var_99_pct) / 100).toFixed(2)),
        cvar_99_usdt: Number(((nextEquity * current.portfolioVar.parametric.cvar_99_pct) / 100).toFixed(2)),
      },
      historical: {
        ...current.portfolioVar.historical,
        var_95_usdt: Number(((nextEquity * current.portfolioVar.historical.var_95_pct) / 100).toFixed(2)),
        cvar_95_usdt: Number(((nextEquity * current.portfolioVar.historical.cvar_95_pct) / 100).toFixed(2)),
        var_99_usdt: Number(((nextEquity * current.portfolioVar.historical.var_99_pct) / 100).toFixed(2)),
        cvar_99_usdt: Number(((nextEquity * current.portfolioVar.historical.cvar_99_pct) / 100).toFixed(2)),
      },
      diversification: {
        ...current.portfolioVar.diversification,
        standalone_var_95_usdt: Number(
          ((nextEquity * current.portfolioVar.diversification.standalone_var_95_pct) / 100).toFixed(2)
        ),
        diversified_var_95_usdt: Number(
          ((nextEquity * current.portfolioVar.diversification.diversified_var_95_pct) / 100).toFixed(2)
        ),
        diversification_savings_usdt: Number(
          (
            (nextEquity *
              (current.portfolioVar.diversification.standalone_var_95_pct -
                current.portfolioVar.diversification.diversified_var_95_pct)) /
            100
          ).toFixed(2)
        ),
      },
    },
    exchanges: nextExchanges,
  };
}
