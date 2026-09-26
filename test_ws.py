import asyncio
import json
import websockets
import sys

sys.stdout.reconfigure(encoding='utf-8')

async def test_czur_command_ws():
    uri = "ws://127.0.0.1:17090"
    print(f"Connecting to {uri} ...")
    try:
        async with websockets.connect(uri) as ws:
            print("Connected successfully!")
            
            # Helper to send RPC and wait for response
            req_id = 1
            async def send_rpc(method, params=None):
                nonlocal req_id
                msg = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "request_id": str(req_id),
                    "method": method,
                    "params": params or {}
                }
                req_id += 1
                await ws.send(json.dumps(msg))
                print(f"\n--> Sent: {method} (params={params})")
                resp = await ws.recv()
                print(f"<-- Recv: {resp}")
                try:
                    return json.loads(resp)
                except:
                    return resp

            # Test basic methods
            await send_rpc("system.ping")
            await send_rpc("system.info")
            await send_rpc("system.capabilities")
            
            # Try auth
            auth_res = await send_rpc("auth.create_session", {"app_id": "test_app", "app_key": "test_key"})
            
            # Try device list
            await send_rpc("device.list")
            
    except Exception as e:
        print("WS Error:", e)

if __name__ == "__main__":
    asyncio.run(test_czur_command_ws())
