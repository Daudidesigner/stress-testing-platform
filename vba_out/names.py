import zipfile, re

z = zipfile.ZipFile(r'C:\Users\witty\OneDrive\Desktop\stress testing platform\ST_Model.xlsm')
d = z.read('xl/workbook.xml').decode('utf-8', 'replace')
names = re.findall(r'<definedName([^>]*)>(.*?)</definedName>', d, re.S)
print('definedName count:', len(names))
ext = 0
for attrs, t in names:
    if ('[' in t and ']' in t) or 'http' in t.lower() or '\\\\' in t or ':' in t.split('!')[0][:3]:
        print('  EXTERNAL-ISH:', attrs.strip()[:60], '->', t[:90])
        ext += 1
print('external-ish:', ext)
print('sample names:', [t[:40] for _, t in names[:12]])

# check chart/drawing external references too
for n in z.namelist():
    if n.endswith('.rels'):
        rel = z.read(n).decode('utf-8', 'replace')
        for m in re.finditer(r'Target="([^"]+)"[^>]*TargetMode="External"', rel):
            print('EXTERNAL REL in', n, '->', m.group(1))
