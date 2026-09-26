import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

def extract_strings(file_path, min_len=4):
    with open(file_path, 'rb') as f:
        data = f.read()
    
    # ASCII strings
    ascii_strings = re.findall(b'[\x20-\x7E]{' + str(min_len).encode() + b',}', data)
    return [s.decode('ascii', errors='ignore') for s in ascii_strings]

strings = extract_strings(r"C:\Program Files\CZUR\sdk-open\sdk_open_app.exe")
print(f"Total strings extracted: {len(strings)}")

interesting = []
for s in strings:
    if any(k in s.lower() for k in ["auth.create_session", "activate_offline", "token", "session_token", "api_key", "czur_sdk", "license"]):
        interesting.append(s)

print("Interesting strings in sdk_open_app.exe:")
for s in interesting[:50]:
    print("  ", s)
