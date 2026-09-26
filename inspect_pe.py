import pefile
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

dll_dir = r"C:\Program Files\CZUR\sdk-open"

def print_exports(dll_name):
    pe_path = os.path.join(dll_dir, dll_name)
    pe = pefile.PE(pe_path)
    print(f"\n=== EXPORTS OF {dll_name} ===")
    if hasattr(pe, 'DIRECTORY_ENTRY_EXPORT'):
        for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
            name = exp.name.decode('utf-8') if exp.name else f"Ordinal_{exp.ordinal}"
            print(f"  {name}")

print_exports("sdk_private_auth_c_api.dll")
print_exports("sdk_private_providers.dll")
print_exports("czcv_ocr_api.dll")
