"""One local stdio process. No network listener or model-controlled entrypoint."""

import asyncio
import logging
import os

from mcp.server import Server
from mcp.server.stdio import stdio_server

from src.core.exceptions import DatabaseOperationError, ResourceNotFoundError
from src.database.engine import get_engine
from src.knowledge.service import RetrievalError, provider
from src.protocol.registry import SERVER, Reply, ServiceError, execute
from src.protocol.wire import Verifier, definitions
from src.services.approval_policy import Forbidden


async def main():
    logging.disable(logging.CRITICAL)
    verifier = Verifier(bytes.fromhex(os.environ.pop("RESOLVE_PIPE_KEY")))
    engine = get_engine(os.environ.pop("RESOLVE_PIPE_DB"))
    server = Server(SERVER)
    try:
        backend = provider()
    except RetrievalError:
        backend = None

    @server.list_tools()
    async def tools():
        return definitions()

    @server.call_tool()
    async def call(name, arguments):
        def failed(category):
            return Reply(
                tool=name,
                status="denied" if category == "unauthorized" else "failed",
                data={},
                evidence=[],
                error=category,
            ).model_dump(mode="json", exclude_none=True)

        try:
            meta = server.request_context.meta
            identity, corr = verifier.check(meta.model_dump() if meta else {}, name, arguments)
            result = await asyncio.to_thread(
                execute, engine, identity, name, arguments, corr, backend
            )
            return result.model_dump(mode="json", exclude_none=True)
        except (Forbidden, ResourceNotFoundError):
            return failed("unauthorized")
        except DatabaseOperationError:
            return failed("storage")
        except RetrievalError as exc:
            return failed(exc.kind)
        except ServiceError as exc:
            return failed(
                exc.category
                if exc.category in {"unauthorized", "unavailable"}
                else "invalid_response"
            )
        except Exception:
            return failed("unavailable")

    try:
        async with stdio_server() as (incoming, outgoing):
            await server.run(incoming, outgoing, server.create_initialization_options())
    finally:
        if backend:
            backend.close()
        engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
