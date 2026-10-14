import struct
import olefile
from oletools.olevba import decompress_stream

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'
o = olefile.OleFileIO(BASE)


def find_container(raw):
    """Return (start, nchunks) of the compressed container that ends exactly at EOF."""
    n = len(raw)
    for k in range(0, n - 3):
        if raw[k] != 0x01:
            continue
        pos = k + 1
        nch = 0
        bad = False
        while pos < n:
            if pos + 2 > n:
                bad = True
                break
            h = struct.unpack('<H', raw[pos:pos + 2])[0]
            if ((h >> 12) & 0x7) != 3:
                bad = True
                break
            pos += 2 + (h & 0x0FFF) + 1
            nch += 1
            if nch > 500:
                bad = True
                break
        if not bad and pos == n:
            return k, nch
    return None


streams = sorted([ '/'.join(e) for e in o.listdir() if e[0] == 'VBA' and len(e) == 2 ])
print('%-24s %8s %8s %6s %8s  %s' % ('stream', 'rawsize', 'cchstart', 'chunks', 'decomplen', 'first line'))
for s in streams:
    raw = o.openstream(s).read()
    r = find_container(raw)
    if r is None:
        print('%-24s %8d  NO CONTAINER FOUND' % (s, len(raw)))
        continue
    k, nch = r
    d = decompress_stream(bytearray(raw[k:]))
    txt = d.decode('cp1252', 'replace')
    first = txt.splitlines()[0] if txt.splitlines() else ''
    print('%-24s %8d %8d %6d %8d  %s' % (s, len(raw), k, nch, len(d), first))
