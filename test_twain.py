import asyncio
import json
import websockets
import sys

sys.stdout.reconfigure(encoding='utf-8')

async def test_twain():
    async with websockets.connect("ws://127.0.0.1:17090") as ws:
        async def call(method, params=None):
            msg = {
                "jsonrpc": "2.0",
                "id": "1",
                "request_id": "1",
                "method": method,
                "params": params or {}
            }
            await ws.send(json.dumps(msg))
            resp = await ws.recv()
            print(f"[{method}] => {resp}")
            return json.loads(resp)

        await call("twain.status")
        await call("twain.list")

asyncio.run(test_twain())
