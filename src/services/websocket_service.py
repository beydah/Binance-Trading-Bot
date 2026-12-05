"""Real-time Binance WebSocket stream manager for kline prices and user data."""

from __future__ import annotations

import inspect
import threading
import time
from typing import Any, Callable

from binance import ThreadedWebsocketManager

from src.config import settings
from src.data import storage as STORE
from src.services import telemetry
from src.utils.logger import LOGGER


def _normalize_symbol(coin_or_symbol: str) -> str:
    """Normalize a coin ticker or symbol into an uppercase `<BASE>USDT` pair."""
    cleaned = (coin_or_symbol or "").upper().strip()
    if not cleaned:
        return ""
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned
    return f"{cleaned}USDT"


def _invoke_with_matching_signature(func: Callable[..., Any], **kwargs: Any) -> Any:
    """Invoke `func` passing only the keyword arguments accepted by its signature."""
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return func(**kwargs)

    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return func(**kwargs)

    filtered = {key: value for key, value in kwargs.items() if key in params}
    return func(**filtered)


class RealtimeStreamManager:
    """Manage Binance WebSocket kline and user-data streams with watchdog recovery."""

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        testnet: bool | None = None,
        stale_timeout: float = 60.0,
        twm_factory: Callable[..., Any] | None = None,
    ) -> None:
        """Initialize the stream manager for keyless public or authenticated operation."""
        self._api_key = api_key
        self._api_secret = api_secret
        self._testnet = testnet
        self.stale_timeout = float(stale_timeout)
        self._twm_factory = twm_factory
        self._lock = threading.RLock()

        self.running: bool = False
        self.mode: str = "stopped"
        self.twm: Any | None = None
        self.subscribed_streams: list[str] = []
        self.subscribed_symbols: list[str] = []
        self.interval: str = "1m"
        self.include_user_stream: bool = True

        self.latest_prices: dict[str, float] = {}
        self.latest_price_ts: dict[str, float] = {}
        self.latest_klines: dict[tuple[str, str], dict[str, Any]] = {}
        self.live_balances: dict[str, dict[str, float]] = {}

        self.messages_received: int = 0
        self.reconnect_count: int = 0
        self.last_kline_ts: float | None = None
        self.last_user_ts: float | None = None
        self.last_activity_ts: float | None = None

    def _resolve_credentials(self) -> tuple[str, str, bool]:
        """Resolve Binance API credentials and testnet flag."""
        api_key = (self._api_key if self._api_key is not None else settings.binance_key) or ""
        api_secret = (
            self._api_secret if self._api_secret is not None else settings.binance_secret
        ) or ""
        testnet = bool(
            self._testnet if self._testnet is not None else settings.binance_testnet
        )
        return api_key.strip(), api_secret.strip(), testnet

    def _create_twm(self, api_key: str, api_secret: str, testnet: bool) -> Any:
        """Instantiate a `ThreadedWebsocketManager` or custom test factory instance."""
        if self._twm_factory is not None:
            return _invoke_with_matching_signature(
                self._twm_factory,
                api_key=api_key,
                api_secret=api_secret,
                testnet=testnet,
            )
        return ThreadedWebsocketManager(
            api_key=api_key or None,
            api_secret=api_secret or None,
            testnet=testnet,
        )

    def _resolve_symbols(self, symbols: list[str] | None) -> list[str]:
        """Normalize and deduplicate target trading symbols."""
        if symbols is None:
            raw_symbols = STORE.load_coinlist() or ["BTC"]
        else:
            raw_symbols = list(symbols)

        normalized: list[str] = []
        seen: set[str] = set()
        for item in raw_symbols:
            sym = _normalize_symbol(item)
            if sym and sym not in seen:
                seen.add(sym)
                normalized.append(sym)
        return normalized

    def _stop_twm_quietly(self, twm: Any | None) -> None:
        """Attempt to stop a TWM instance without raising."""
        if twm is None:
            return
        try:
            twm.stop()
        except Exception as exc:
            LOGGER.warning("Error stopping WebSocket manager: %s", exc)

    def start(
        self,
        symbols: list[str] | None = None,
        interval: str = "1m",
        include_user_stream: bool = True,
    ) -> dict[str, Any]:
        """Start kline sockets and, when API keys are present, the user-data socket."""
        with self._lock:
            if self.twm is not None:
                self._stop_twm_quietly(self.twm)
                self.twm = None

            api_key, api_secret, testnet = self._resolve_credentials()
            has_keys = bool(api_key and api_secret)
            normalized_symbols = self._resolve_symbols(symbols)

            twm = self._create_twm(api_key=api_key, api_secret=api_secret, testnet=testnet)
            subscribed: list[str] = []
            try:
                twm.start()
                for symbol in normalized_symbols:
                    stream_name = twm.start_kline_socket(
                        callback=self.handle_kline_message,
                        symbol=symbol,
                        interval=interval,
                    )
                    subscribed.append(
                        str(stream_name) if stream_name else f"{symbol.lower()}@kline_{interval}"
                    )

                mode = "public"
                if include_user_stream and has_keys:
                    try:
                        user_stream = twm.start_user_socket(callback=self.handle_user_message)
                        subscribed.append(str(user_stream) if user_stream else "user_data")
                        mode = "authenticated"
                    except Exception as exc:
                        LOGGER.error("Failed to start user-data socket; running in public mode: %s", exc)
            except Exception:
                self._stop_twm_quietly(twm)
                self.running = False
                self.mode = "stopped"
                self.subscribed_streams = []
                telemetry.set_ws_active_streams("kline", 0)
                telemetry.set_ws_active_streams("user", 0)
                raise

            now = time.time()
            self.twm = twm
            self.running = True
            self.mode = mode
            self.subscribed_streams = subscribed
            self.subscribed_symbols = normalized_symbols
            self.interval = interval
            self.include_user_stream = bool(include_user_stream)
            self.last_activity_ts = now

            kline_streams = sum(1 for stream in subscribed if "user" not in stream.lower())
            user_streams = len(subscribed) - kline_streams
            telemetry.set_ws_active_streams("kline", kline_streams)
            telemetry.set_ws_active_streams("user", user_streams)

            LOGGER.info(
                "WebSocket streams started (mode=%s, streams=%s)",
                self.mode,
                self.subscribed_streams,
            )
            return self.get_status()

    def stop(self) -> dict[str, Any]:
        """Stop all active WebSocket streams and reset running state."""
        with self._lock:
            self._stop_twm_quietly(self.twm)
            self.twm = None
            self.running = False
            self.mode = "stopped"
            self.subscribed_streams = []
            telemetry.set_ws_active_streams("kline", 0)
            telemetry.set_ws_active_streams("user", 0)
            return self.get_status()

    def handle_kline_message(self, msg: dict[str, Any]) -> None:
        """Process an incoming kline WebSocket message and update price/candle caches."""
        if not isinstance(msg, dict):
            return

        payload = msg.get("data") if isinstance(msg.get("data"), dict) else msg
        if payload.get("e") == "error":
            LOGGER.warning("WebSocket kline stream error: %s", payload)
            return

        kline = payload.get("k")
        kline_data = kline if isinstance(kline, dict) else payload
        raw_symbol = payload.get("s") or kline_data.get("s") or ""
        symbol = _normalize_symbol(str(raw_symbol))
        close_raw = kline_data.get("c")
        if close_raw is None:
            close_raw = payload.get("c") or payload.get("price")

        if not symbol or close_raw is None:
            return

        try:
            close_price = float(close_raw)
        except (TypeError, ValueError):
            return

        interval = str(kline_data.get("i") or self.interval or "1m")
        now = time.time()

        with self._lock:
            self.latest_prices[symbol] = close_price
            self.latest_price_ts[symbol] = now
            self.latest_klines[(symbol, interval)] = dict(kline_data)
            self.last_kline_ts = now
            self.last_activity_ts = now
            self.messages_received += 1

    def _record_filled_execution(self, payload: dict[str, Any]) -> None:
        """Best-effort record a filled execution report via `src.data.ledger`."""
        try:
            from src.data import ledger as ledger_mod

            record_fn = getattr(ledger_mod, "record_order_execution", None)
            if not callable(record_fn):
                return
        except Exception as exc:
            LOGGER.debug("Ledger module unavailable for execution recording: %s", exc)
            return

        symbol = _normalize_symbol(str(payload.get("s") or ""))
        side = str(payload.get("S") or "").upper()
        order_id = str(payload.get("i") or "")
        status = str(payload.get("X") or "")
        fee_asset = str(payload.get("N") or "")

        try:
            quantity = float(payload.get("z") or payload.get("l") or payload.get("q") or 0.0)
        except (TypeError, ValueError):
            quantity = 0.0

        try:
            price = float(payload.get("L") or payload.get("p") or 0.0)
        except (TypeError, ValueError):
            price = 0.0

        if price == 0.0 and quantity > 0 and payload.get("Z"):
            try:
                price = float(payload["Z"]) / quantity
            except (TypeError, ValueError, ZeroDivisionError):
                price = 0.0

        try:
            fee = float(payload.get("n") or 0.0)
        except (TypeError, ValueError):
            fee = 0.0

        usdt_amount = round(quantity * price, 8) if quantity > 0 and price > 0 else 0.0
        execution_record = {
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
            "price": price,
            "usdt_amount": usdt_amount,
            "order_id": order_id,
            "status": status,
            "fee": fee,
            "fee_asset": fee_asset,
            "source": "websocket",
        }

        try:
            sig = inspect.signature(record_fn)
            params = list(sig.parameters.values())
            if (
                len(params) == 1
                and params[0].kind
                in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                and params[0].name not in ("symbol", "coin")
            ):
                record_fn(execution_record)
                return
        except (TypeError, ValueError):
            pass

        try:
            _invoke_with_matching_signature(
                record_fn,
                symbol=symbol,
                side=side,
                quantity=quantity,
                qty=quantity,
                price=price,
                usdt_amount=usdt_amount,
                order_id=order_id,
                status=status,
                fee=fee,
                fee_asset=fee_asset,
                source="websocket",
                raw=payload,
            )
        except Exception as exc:
            LOGGER.warning("Best-effort ledger execution recording failed: %s", exc)

    def handle_user_message(self, msg: dict[str, Any]) -> None:
        """Process an incoming user-data stream event (`executionReport` or `outboundAccountPosition`)."""
        if not isinstance(msg, dict):
            return

        payload = msg.get("data") if isinstance(msg.get("data"), dict) else msg
        event_type = payload.get("e")
        if event_type == "error":
            LOGGER.warning("WebSocket user stream error: %s", payload)
            return

        now = time.time()
        with self._lock:
            self.last_user_ts = now
            self.last_activity_ts = now
            self.messages_received += 1

            if event_type == "outboundAccountPosition":
                for entry in payload.get("B", []):
                    if not isinstance(entry, dict):
                        continue
                    asset = str(entry.get("a") or "").upper().strip()
                    if not asset:
                        continue
                    try:
                        free = float(entry.get("f") or 0.0)
                        locked = float(entry.get("l") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    self.live_balances[asset] = {
                        "free": free,
                        "locked": locked,
                        "total": free + locked,
                    }

        if event_type == "executionReport" and str(payload.get("X") or "").upper() == "FILLED":
            self._record_filled_execution(payload)

    def check_watchdog(self, now: float | None = None) -> bool:
        """Restart the WebSocket manager if running and idle past `stale_timeout`."""
        with self._lock:
            if not self.running or self.last_activity_ts is None:
                return False

            current_time = time.time() if now is None else float(now)
            if current_time - self.last_activity_ts <= self.stale_timeout:
                return False

            symbols = list(self.subscribed_symbols)
            interval = self.interval
            include_user_stream = self.include_user_stream

            LOGGER.warning(
                "WebSocket stream stale (idle=%.1fs > %.1fs); reconnecting...",
                current_time - self.last_activity_ts,
                self.stale_timeout,
            )
            self.stop()
            self.start(
                symbols=symbols,
                interval=interval,
                include_user_stream=include_user_stream,
            )
            self.reconnect_count += 1
            self.last_activity_ts = current_time
            telemetry.record_ws_reconnect("kline")
            if self.mode == "authenticated":
                telemetry.record_ws_reconnect("user")
            return True

    def get_cached_price(
        self,
        coin_or_symbol: str,
        max_age_seconds: float = 15.0,
    ) -> float | None:
        """Return the latest cached spot price if present and fresher than `max_age_seconds`."""
        symbol = _normalize_symbol(coin_or_symbol)
        if not symbol:
            return None

        with self._lock:
            price = self.latest_prices.get(symbol)
            ts = self.latest_price_ts.get(symbol)
            if price is None or ts is None:
                return None
            if max_age_seconds >= 0 and (time.time() - ts) > max_age_seconds:
                return None
            return float(price)

    def get_status(self) -> dict[str, Any]:
        """Return current stream status, subscribed streams, and telemetry counters."""
        with self._lock:
            return {
                "running": bool(self.running),
                "mode": self.mode,
                "subscribed_streams": list(self.subscribed_streams),
                "cached_symbols": sorted(self.latest_prices.keys()),
                "messages_received": int(self.messages_received),
                "reconnect_count": int(self.reconnect_count),
                "last_kline_ts": self.last_kline_ts,
                "last_user_ts": self.last_user_ts,
            }


STREAM_MANAGER = RealtimeStreamManager()


def start_streams(
    symbols: list[str] | None = None,
    interval: str = "1m",
    include_user_stream: bool = True,
) -> dict[str, Any]:
    """Start the shared `STREAM_MANAGER` WebSocket streams."""
    return STREAM_MANAGER.start(
        symbols=symbols,
        interval=interval,
        include_user_stream=include_user_stream,
    )


def stop_streams() -> dict[str, Any]:
    """Stop the shared `STREAM_MANAGER` WebSocket streams."""
    return STREAM_MANAGER.stop()


def get_stream_status() -> dict[str, Any]:
    """Return telemetry and subscription status for the shared `STREAM_MANAGER`."""
    return STREAM_MANAGER.get_status()


def get_cached_price(coin_or_symbol: str, max_age_seconds: float = 15.0) -> float | None:
    """Return a fresh WebSocket-cached spot price from `STREAM_MANAGER`, or None."""
    return STREAM_MANAGER.get_cached_price(
        coin_or_symbol,
        max_age_seconds=max_age_seconds,
    )
