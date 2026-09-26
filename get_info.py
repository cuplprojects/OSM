import asyncio
import json
import websockets
import sys

sys.stdout.reconfigure(encoding='utf-8')

async def test_info():
    async with websockets.connect("ws://127.0.0.1:17090") as ws:
        msg = {
            "jsonrpc": "2.0",
            "id": "1",
            "request_id": "1",
            "method": "system.info",
            "params": {}
        }
        await ws.send(json.dumps(msg))
        resp = await ws.recv()
        print("SYSTEM INFO:")
        print(json.dumps(json.loads(resp), indent=2))

asyncio.run(test_info())
