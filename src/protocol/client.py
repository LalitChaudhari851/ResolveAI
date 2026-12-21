"""Synchronous graph adapter to a reusable async MCP stdio session."""

import asyncio
import atexit
import os
import secrets
import sys
from concurrent.futures import Future, TimeoutError
from threading import RLock, Thread
from time import perf_counter
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.core.config import ROOT
from src.protocol.registry import REGISTRY, SERVER, ServiceError, authorize, validate, verify_reply
from src.protocol.wire import discover, proof


class Bridge:
    def __init__(self, engine, timeout=15, init_timeout=45):
        self.engine = engine
        self.timeout = timeout
        self.init_timeout = init_timeout
        self.lock = RLock()
        self.thread = None
        self.session = None
        self.initialized_ms = None

    def _parameters(self):
        url = self.engine.url
        if url.get_backend_name() == "sqlite" and url.database in {None, "", ":memory:"}:
            raise ServiceError("unavailable")
        env = {
            k: os.environ[k]
            for k in (
                "RESOLVE_KNOWLEDGE_PROVIDER",
                "TRUSTRAG_BASE_URL",
                "TRUSTRAG_API_KEY",
                "TRUSTRAG_TIMEOUT_SECONDS",
                "TRUSTRAG_RETRIES",
                "TRUSTRAG_TOP_K",
                "TRUSTRAG_ISOLATED_LOCAL",
                "PGPASSWORD",
                "TEMP",
                "TMP",
            )
            if k in os.environ
        }
        env.update(
            RESOLVE_PIPE_KEY=self.key.hex(),
            RESOLVE_PIPE_DB=url.render_as_string(hide_password=False),
            PYTHONUTF8="1",
            PYTHON_DOTENV_DISABLED="1",
        )
        return StdioServerParameters(
            command=sys.executable, args=["-B", "-m", "src.protocol.server"], cwd=ROOT, env=env
        )

    async def _serve(self, ready):
        self.loop = asyncio.get_running_loop()
        self.stop = asyncio.Event()
        try:
            with open(os.devnull, "w") as err:
                async with (
                    stdio_client(self._parameters(), errlog=err) as streams,
                    ClientSession(*streams) as session,
                ):
                    info = await session.initialize()
                    if info.serverInfo.name != SERVER or not info.capabilities.tools:
                        raise ServiceError("discovery_mismatch")
                    found = await session.list_tools()
                    if found.nextCursor:
                        raise ServiceError("discovery_mismatch")
                    self.tools = discover(found.tools)
                    self.session = session
                    ready.set_result(True)
                    await self.stop.wait()
        finally:
            self.session = None

    def _run(self, ready):
        try:
            asyncio.run(self._serve(ready))
        except Exception:
            if not ready.done():
                ready.set_exception(ServiceError("discovery_failed"))

    def start(self):
        with self.lock:
            if self.session and self.thread and self.thread.is_alive():
                return False
            if self.thread and self.thread.is_alive():
                raise ServiceError("unavailable")
            start = perf_counter()
            ready = Future()
            self.key = secrets.token_bytes(32)
            self.thread = Thread(
                target=self._run, args=(ready,), daemon=True, name="resolveai-stdio"
            )
            self.thread.start()
            try:
                ready.result(self.init_timeout)
            except Exception as exc:
                self.close()
                raise ServiceError(
                    "timeout" if isinstance(exc, TimeoutError) else "discovery_failed"
                ) from None
            self.initialized_ms = round(1000 * (perf_counter() - start), 3)
            return True

    def call(self, identity, name, args, correlation=None, timeout=None):
        parsed = validate(name, args)
        args = parsed.model_dump()
        spec = REGISTRY[name]
        authorize(self.engine, identity, spec)
        cold = self.start()
        corr = correlation or uuid4().hex
        with self.lock:
            if not self.session or name not in self.tools:
                raise ServiceError("unavailable")
            session = self.session
            token = proof(self.key, identity, name, args, corr)
            started = perf_counter()
            pending = asyncio.run_coroutine_threadsafe(
                session.call_tool(name, args, meta=token), self.loop
            )
        try:
            response = pending.result(
                min(self.timeout, spec.timeout, timeout if timeout is not None else spec.timeout)
            )
        except Exception as exc:
            pending.cancel()
            with self.lock:
                if self.session is session:
                    self.close()
            raise ServiceError(
                "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            ) from None
        elapsed = round(1000 * (perf_counter() - started), 3)
        actor = authorize(self.engine, identity, spec)
        if response.isError or response.structuredContent is None:
            raise ServiceError("invalid_response")
        result = verify_reply(name, args, response.structuredContent, actor)
        if result.status == "ok" and result.metadata.correlation != corr:
            raise ServiceError("invalid_response")
        return result, dict(
            backend="mcp",
            server=SERVER,
            operation=name,
            discovery="verified",
            round_trip_ms=elapsed,
            initialization_ms=self.initialized_ms if cold else 0,
            correlation=corr,
        )

    def close(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                try:
                    self.loop.call_soon_threadsafe(self.stop.set)
                except (RuntimeError, AttributeError):
                    pass
                self.thread.join(8)
            self.session = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()


_clients = {}
_lock = RLock()


def bridge(engine):
    with _lock:
        if engine not in _clients:
            _clients[engine] = Bridge(engine)
        return _clients[engine]


def close_all():
    with _lock:
        clients = list(_clients.values())
        _clients.clear()
    for client in clients:
        client.close()


atexit.register(close_all)
