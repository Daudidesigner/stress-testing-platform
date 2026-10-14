from oletools.olevba import VBA_Parser
import os, re

vp = VBA_Parser(r'C:\Users\witty\OneDrive\Desktop\stress testing platform\ST_Model.xlsm')
print('is_vba', vp.detect_vba_macros())
os.makedirs(r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\mods', exist_ok=True)

names = []
for (fname, stream, vba_filename, vba_code) in vp.extract_all_macros():
    names.append((vba_filename, len(vba_code), stream))
    safe = re.sub(r'[^A-Za-z0-9_.-]', '_', vba_filename)
    with open(r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\mods' + '\\' + safe + '.txt', 'w', encoding='utf-8') as f:
        f.write(vba_code)

print('MODULES:', len(names))
for n in names:
    print(n[0], '| stream=', n[2], '| chars=', n[1])
