"""Bound requests even when the HTTP client omits Content-Length."""

from starlette.responses import JSONResponse


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = 2_850_000 if scope["path"] == "/v1/tickets" and scope["method"] == "POST" else 65536
        body = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            chunk = msg.get("body", b"")
            if len(body) + len(chunk) > limit:
                return await JSONResponse(
                    {"error": {"category": "TooLarge", "message": "Request too large."}}, 413
                )(scope, receive, send)
            body.extend(chunk)
            if not msg.get("more_body", False):
                break
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
