import ctypes
import os
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')

dll_dir = r"C:\Program Files\CZUR\sdk-open"
curr = os.getcwd()
os.chdir(dll_dir)
os.add_dll_directory(dll_dir)

prov_dll = ctypes.CDLL(os.path.join(dll_dir, "sdk_private_providers.dll"))

prov_dll.czur_sdk_private_device_list_json.argtypes = [ctypes.c_char_p]
prov_dll.czur_sdk_private_device_list_json.restype = ctypes.c_char_p

res = prov_dll.czur_sdk_private_device_list_json(b"{}")
print("Device list in SDK dir:")
if res:
    data = json.loads(res.decode('utf-8', errors='ignore'))
    print(json.dumps(data, indent=2))

os.chdir(curr)
