"""Real-time Binance WebSocket stream manager for kline prices and user data."""

from __future__ import annotations

import asyncio
import inspect
import json
import threading
import time
from typing import Any, Callable

from websockets.asyncio.client import connect

from src.config import settings
from src.data import storage as STORE
from src.services import telemetry
from src.utils.logger import LOGGER

BINANCE_SPOT_WS_URL = "wss://stream.binance.com:9443"
BINANCE_TESTNET_WS_URL = "wss://stream.testnet.binance.vision"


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


class ModernBinanceWebsocketClient:
    """Modern asyncio WebSocket client using `websockets.asyncio.client.connect`."""

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        testnet: bool = False,
        base_ws_url: str | None = None,
        listen_key_provider: Callable[[], str] | None = None,
        listen_key_keepalive: Callable[[str], Any] | None = None,
        reconnect_delay: float = 1.0,
        max_reconnect_delay: float = 30.0,
        keepalive_interval: float = 1800.0,
        ping_interval: float | None = 20.0,
        ping_timeout: float | None = 20.0,
    ) -> None:
        """Initialize the combined-stream WebSocket client."""
        self._api_key = api_key
        self._api_secret = api_secret
        self._testnet = bool(testnet)
        self._base_ws_url = base_ws_url
        self._listen_key_provider = listen_key_provider
        self._listen_key_keepalive = listen_key_keepalive
        self._reconnect_delay = max(0.05, float(reconnect_delay))
        self._max_reconnect_delay = max(self._reconnect_delay, float(max_reconnect_delay))
        self._keepalive_interval = float(keepalive_interval)
        self._ping_interval = ping_interval
        self._ping_timeout = ping_timeout

        self._state_lock = threading.Lock()
        self._callbacks: dict[str, Callable[[dict[str, Any]], Any]] = {}
        self._user_stream_key: str | None = None

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready_event = threading.Event()
        self.connected_event = threading.Event()
        self._stop_requested = False
        self._async_stop_event: asyncio.Event | None = None
        self._async_update_event: asyncio.Event | None = None

    def _resolve_base_ws_url(self) -> str:
        """Return the base WebSocket URL without trailing slash."""
        if self._base_ws_url:
            return self._base_ws_url.rstrip("/")
        return BINANCE_TESTNET_WS_URL if self._testnet else BINANCE_SPOT_WS_URL

    def _build_stream_url(self, streams: list[str]) -> str:
        """Build the combined Binance `/stream?streams=...` URL."""
        base = self._resolve_base_ws_url()
        prefix = base if base.endswith("/stream") else f"{base}/stream"
        return f"{prefix}?streams={'/'.join(streams)}"

    def _snapshot_streams(self) -> list[str]:
        """Return an ordered snapshot of currently registered stream names."""
        with self._state_lock:
            return list(self._callbacks.keys())

    def _signal_update(self) -> None:
        """Wake the background asyncio loop when the stream subscription set changes."""
        with self._state_lock:
            loop = self._loop
            update_event = self._async_update_event
        if loop is not None and update_event is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(update_event.set)
            except RuntimeError:
                pass

    def start(self) -> None:
        """Start the background daemon thread running the asyncio WebSocket loop."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_requested = False
            self._ready_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop_thread,
                name="binance-modern-ws",
                daemon=True,
            )
            self._thread.start()
        self._ready_event.wait(timeout=5.0)

    def start_kline_socket(
        self,
        callback: Callable[[dict[str, Any]], Any],
        symbol: str,
        interval: str = "1m",
    ) -> str:
        """Register a kline stream and return its Binance stream identifier."""
        cleaned_symbol = (symbol or "").strip().lower()
        if not cleaned_symbol:
            raise ValueError("symbol must be a non-empty string")
        stream_name = f"{cleaned_symbol}@kline_{interval}"
        with self._state_lock:
            self._callbacks[stream_name] = callback
        self._signal_update()
        return stream_name

    def start_user_socket(
        self,
        callback: Callable[[dict[str, Any]], Any],
    ) -> str:
        """Obtain a spot listen key, register the user-data stream, and return the key."""
        if self._listen_key_provider is not None:
            listen_key = self._listen_key_provider()
        else:
            from src.services import binance_service

            listen_key = binance_service.create_spot_listen_key(
                api_key=self._api_key,
                api_secret=self._api_secret,
                testnet=self._testnet,
            )

        cleaned_key = str(listen_key or "").strip()
        if not cleaned_key:
            raise RuntimeError("Failed to obtain Binance spot listen key")

        with self._state_lock:
            if self._user_stream_key and self._user_stream_key != cleaned_key:
                self._callbacks.pop(self._user_stream_key, None)
            self._user_stream_key = cleaned_key
            self._callbacks[cleaned_key] = callback
        self._signal_update()
        return cleaned_key

    def stop(self) -> None:
        """Signal the asyncio loop to shut down and join the background daemon thread."""
        with self._state_lock:
            self._stop_requested = True
            loop = self._loop
            stop_event = self._async_stop_event
            update_event = self._async_update_event
            thread = self._thread

        if loop is not None and not loop.is_closed():
            def _trigger_stop() -> None:
                if stop_event is not None:
                    stop_event.set()
                if update_event is not None:
                    update_event.set()

            try:
                loop.call_soon_threadsafe(_trigger_stop)
            except RuntimeError:
                pass

        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        with self._state_lock:
            self._thread = None
        self.connected_event.clear()

    def _lookup_callback(
        self,
        stream_name: str,
        payload: dict[str, Any],
    ) -> Callable[[dict[str, Any]], Any] | None:
        """Find the callback for a stream name or unwrapped payload."""
        with self._state_lock:
            if stream_name:
                cb = self._callbacks.get(stream_name)
                if cb is not None:
                    return cb
                lowered = stream_name.lower()
                for key, value in self._callbacks.items():
                    if key.lower() == lowered:
                        return value

            event_type = payload.get("e")
            if event_type == "kline":
                kline = payload.get("k")
                kline_data = kline if isinstance(kline, dict) else payload
                sym = str(payload.get("s") or kline_data.get("s") or "").lower()
                interval = str(kline_data.get("i") or "1m")
                if sym:
                    return self._callbacks.get(f"{sym}@kline_{interval}")
            elif self._user_stream_key:
                return self._callbacks.get(self._user_stream_key)
        return None

    def _dispatch_message(self, raw_message: str | bytes) -> None:
        """Parse an incoming WebSocket JSON frame, unwrap `data`, and invoke its callback."""
        if isinstance(raw_message, bytes):
            try:
                raw_message = raw_message.decode("utf-8")
            except UnicodeDecodeError:
                return
        try:
            msg = json.loads(raw_message)
        except (TypeError, ValueError):
            return
        if not isinstance(msg, dict):
            return

        if "stream" in msg and "data" in msg:
            stream_name = str(msg.get("stream") or "")
            raw_data = msg.get("data")
            if not isinstance(raw_data, dict):
                return
            payload = raw_data
        else:
            stream_name = ""
            payload = msg

        callback = self._lookup_callback(stream_name, payload)
        if callback is None:
            return
        try:
            callback(payload)
        except Exception as exc:
            LOGGER.warning("WebSocket callback failed for stream %s: %s", stream_name or "<raw>", exc)

    def _send_listen_key_keepalive(self, listen_key: str) -> None:
        """Keep the active spot listen key alive via injected callback or `binance_service`."""
        if self._listen_key_keepalive is not None:
            self._listen_key_keepalive(listen_key)
            return
        if self._listen_key_provider is not None:
            return
        from src.services import binance_service

        binance_service.keepalive_spot_listen_key(
            listen_key,
            api_key=self._api_key,
            api_secret=self._api_secret,
            testnet=self._testnet,
        )

    async def _keepalive_loop(self, stop_event: asyncio.Event) -> None:
        """Periodically ping the user-data listen key while connected."""
        while not stop_event.is_set() and not self._stop_requested:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self._keepalive_interval)
                return
            except asyncio.TimeoutError:
                pass

            with self._state_lock:
                listen_key = self._user_stream_key
            if not listen_key:
                continue
            try:
                await asyncio.to_thread(self._send_listen_key_keepalive, listen_key)
            except Exception as exc:
                LOGGER.warning("Listen key keepalive failed: %s", exc)

    async def _sleep_or_stop(
        self,
        delay: float,
        stop_event: asyncio.Event,
        update_event: asyncio.Event | None = None,
    ) -> None:
        """Sleep up to `delay` seconds, returning early if stop or update fires."""
        if delay <= 0:
            return
        waiters: set[asyncio.Task[Any]] = {asyncio.create_task(stop_event.wait())}
        if update_event is not None:
            waiters.add(asyncio.create_task(update_event.wait()))
        try:
            done, pending = await asyncio.wait(
                waiters,
                timeout=delay,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                task.result()
        except asyncio.CancelledError:
            for task in waiters:
                task.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)
            raise

    async def _consume_connection(
        self,
        ws: Any,
        connected_streams: list[str],
        stop_event: asyncio.Event,
        update_event: asyncio.Event,
    ) -> None:
        """Read frames from an open WebSocket until closed, stopped, or streams change."""
        keepalive_task: asyncio.Task[Any] | None = None
        if self._user_stream_key and self._keepalive_interval > 0:
            keepalive_task = asyncio.create_task(self._keepalive_loop(stop_event))

        async def _read_frames() -> None:
            async for raw_message in ws:
                if self._stop_requested or stop_event.is_set():
                    break
                self._dispatch_message(raw_message)

        recv_task = asyncio.create_task(_read_frames())
        try:
            while not self._stop_requested and not stop_event.is_set():
                update_task = asyncio.create_task(update_event.wait())
                done, pending = await asyncio.wait(
                    {recv_task, update_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if update_task in pending:
                    update_task.cancel()
                    await asyncio.gather(update_task, return_exceptions=True)

                if recv_task in done:
                    recv_task.result()
                    return

                if update_task in done:
                    update_event.clear()
                    if self._snapshot_streams() != connected_streams:
                        return
        finally:
            if not recv_task.done():
                recv_task.cancel()
            await asyncio.gather(recv_task, return_exceptions=True)
            if keepalive_task is not None:
                keepalive_task.cancel()
                await asyncio.gather(keepalive_task, return_exceptions=True)

    async def _connect_and_consume(
        self,
        url: str,
        streams: list[str],
        stop_event: asyncio.Event,
        update_event: asyncio.Event,
    ) -> None:
        """Open a WebSocket connection to `url` and process incoming frames."""
        async with connect(
            url,
            ping_interval=self._ping_interval,
            ping_timeout=self._ping_timeout,
        ) as ws:
            self.connected_event.set()
            await self._consume_connection(ws, streams, stop_event, update_event)

    async def _runner(self) -> None:
        """Main asyncio connection loop with stream-update coalescing and reconnect backoff."""
        assert self._async_stop_event is not None
        assert self._async_update_event is not None
        stop_event = self._async_stop_event
        update_event = self._async_update_event
        backoff = self._reconnect_delay

        while not self._stop_requested and not stop_event.is_set():
            update_event.clear()
            streams = self._snapshot_streams()
            if not streams:
                stop_wait = asyncio.create_task(stop_event.wait())
                update_wait = asyncio.create_task(update_event.wait())
                _, pending = await asyncio.wait(
                    {stop_wait, update_wait},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                if stop_event.is_set() or self._stop_requested:
                    break
                # Coalesce consecutive registrations immediately after start().
                await self._sleep_or_stop(0.02, stop_event)
                continue

            url = self._build_stream_url(streams)
            conn_task = asyncio.create_task(
                self._connect_and_consume(url, streams, stop_event, update_event)
            )
            stop_wait = asyncio.create_task(stop_event.wait())
            try:
                done, pending = await asyncio.wait(
                    {conn_task, stop_wait},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                if conn_task in done and not conn_task.cancelled():
                    exc = conn_task.exception()
                    if exc is not None:
                        raise exc
                    backoff = self._reconnect_delay
            except asyncio.CancelledError:
                break
            except Exception as exc:
                if self._stop_requested or stop_event.is_set():
                    break
                LOGGER.warning("WebSocket connection error (%s): %s", url, exc)
            finally:
                self.connected_event.clear()

            if self._stop_requested or stop_event.is_set():
                break
            if update_event.is_set() or self._snapshot_streams() != streams:
                await self._sleep_or_stop(0.02, stop_event)
                continue

            await self._sleep_or_stop(backoff, stop_event, update_event)
            backoff = min(backoff * 2.0, self._max_reconnect_delay)

    def _run_loop_thread(self) -> None:
        """Create, run, and cleanly tear down the dedicated asyncio event loop."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self._state_lock:
            self._loop = loop
            self._async_stop_event = asyncio.Event()
            self._async_update_event = asyncio.Event()
        self._ready_event.set()
        try:
            loop.run_until_complete(self._runner())
        except Exception as exc:
            if not self._stop_requested:
                LOGGER.warning("WebSocket runner exited with error: %s", exc)
        finally:
            try:
                pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            with self._state_lock:
                self._loop = None
                self._async_stop_event = None
                self._async_update_event = None
            loop.close()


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
        """Instantiate a `ModernBinanceWebsocketClient` or custom test factory instance."""
        if self._twm_factory is not None:
            return _invoke_with_matching_signature(
                self._twm_factory,
                api_key=api_key,
                api_secret=api_secret,
                testnet=testnet,
            )
        return ModernBinanceWebsocketClient(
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
            kline_streams = 0
            user_streams = 0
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
                    kline_streams += 1

                mode = "public"
                if include_user_stream and has_keys:
                    try:
                        user_stream = twm.start_user_socket(callback=self.handle_user_message)
                        subscribed.append(str(user_stream) if user_stream else "user_data")
                        user_streams = 1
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
