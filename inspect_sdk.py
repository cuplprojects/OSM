import re
import json
import urllib.request
import urllib.error

def inspect_js():
    try:
        with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()
        print(f"JS Bundle size: {len(text)} chars")
        
        # Look for API endpoints, websocket, methods, action names
        api_patterns = set(re.findall(r'["\'](/api/[a-zA-Z0-9_\-\/]+)["\']', text))
        print("API endpoints found:", sorted(list(api_patterns)))
        
        ws_patterns = set(re.findall(r'["\'](ws[s]?://[a-zA-Z0-9_\-\.\:\/]+)["\']', text))
        print("WS patterns found:", sorted(list(ws_patterns)))

        # Look for RPC methods or command names
        # Let's search for keywords like 'device', 'scan', 'preview', 'capture', 'connect', 'camera', 'ocr'
        action_matches = set(re.findall(r'["\']([a-zA-Z0-9_]+/(?:open|close|start|stop|scan|preview|get|set|capture|list|init)[a-zA-Z0-9_]*)["\']', text, re.IGNORECASE))
        print("Action candidates:", sorted(list(action_matches))[:30])

        # Find any exported methods or classes
        method_matches = set(re.findall(r'(\b(?:getDevices|openDevice|closeDevice|startPreview|stopPreview|captureImage|grabImage|scan|setParam|getParam|takePhoto)\b)', text))
        print("Method matches:", sorted(list(method_matches)))

    except Exception as e:
        print(f"Error inspecting JS: {e}")

def test_http_endpoints():
    endpoints = [
        "/",
        "/api",
        "/api/version",
        "/api/device/list",
        "/api/devices",
        "/quick-start",
        "/connection-auth"
    ]
    for ep in endpoints:
        url = f"http://127.0.0.1:17081{ep}"
        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=2) as resp:
                status = resp.status
                content_type = resp.headers.get('Content-Type', '')
                data = resp.read(500)
                print(f"[SUCCESS] {ep} -> {status}, type: {content_type}, preview: {data[:100]}")
        except urllib.error.HTTPError as e:
            print(f"[HTTP ERR] {ep} -> {e.code} {e.reason}")
        except Exception as e:
            print(f"[ERR] {ep} -> {e}")

if __name__ == "__main__":
    print("=== JS INSPECTION ===")
    inspect_js()
    print("\n=== HTTP TEST ===")
    test_http_endpoints()
