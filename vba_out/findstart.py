import struct
import olefile

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'
o = olefile.OleFileIO(BASE)


def walk(raw, start):
    """Try to walk a compressed container from `start`. Returns (nchunks, endpos)."""
    if raw[start] != 0x01:
        return None
    pos = start + 1
    n = len(raw)
    nch = 0
    while pos < n:
        if pos + 2 > n:
            return None
        h = struct.unpack('<H', raw[pos:pos + 2])[0]
        # signature bits 12-14 must be 0b011
        if ((h >> 12) & 0x7) != 3:
            return None
        ds = (h & 0xFFF) + 1
        pos += 2 + ds
        nch += 1
        if nch > 500:
            return None
    if pos == n:
        return nch
    return None


for stream in ['VBA/Function_and_Subs', 'VBA/ThisWorkbook', 'VBA/Sheet5',
               'VBA/Sheet1', 'VBA/dir']:
    raw = o.openstream(stream).read()
    hits = []
    for k in range(0, min(len(raw) - 3, 4096)):
        r = walk(raw, k)
        if r is not None:
            hits.append((k, r))
            if len(hits) > 6:
                break
    print('%-26s raw=%-6d container-start candidates: %s' % (stream, len(raw), hits))
