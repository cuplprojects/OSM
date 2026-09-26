import asyncio
import json
import websockets
import sys

sys.stdout.reconfigure(encoding='utf-8')

async def try_auth(token):
    async with websockets.connect("ws://127.0.0.1:17090") as ws:
        msg = {
            "jsonrpc": "2.0",
            "id": "1",
            "request_id": "1",
            "method": "auth.create_session",
            "params": {"token": token}
        }
        await ws.send(json.dumps(msg))
        resp = await ws.recv()
        print(f"Token '{token}': {resp}")
        return json.loads(resp)

async def main():
    tokens = ["demo-token", "demo", "test", "czur", "123456", ""]
    for t in tokens:
        try:
            await try_auth(t)
        except Exception as e:
            print(f"Error for '{t}':", e)

asyncio.run(main())
