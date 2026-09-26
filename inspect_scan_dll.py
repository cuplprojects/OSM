import pefile
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

pe_path = r"C:\Program Files\CZUR\sdk-open\czcv_scan.dll"
pe = pefile.PE(pe_path)
print("=== EXPORTS OF czcv_scan.dll ===")
if hasattr(pe, 'DIRECTORY_ENTRY_EXPORT'):
    for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        name = exp.name.decode('utf-8') if exp.name else f"Ordinal_{exp.ordinal}"
        print(f"  {name}")
