"""Why does the HMAC differ? Compare signed bytes vs bytes httpx actually sent."""

import asyncio
import json

import httpx

PAYLOAD = {"a": 1, "b": [1, 2], "c": {"x": "y"}, "ts": 1787600.5}
SECRET = "change-me"


async def main() -> None:
    captured = {}

    def handler(request):
        captured["body"] = request.read()
        captured["ctype"] = request.headers.get("content-type")
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        await client.post("https://t.test/x", json=PAYLOAD)

    ours = json.dumps(PAYLOAD, default=str).encode()
    theirs = captured["body"]
    print("equal:", ours == theirs)
    print("ours  :", ours[:120])
    print("theirs:", theirs[:120])
    print("ctype :", captured["ctype"])


asyncio.run(main())
