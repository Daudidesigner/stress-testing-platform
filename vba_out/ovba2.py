import struct
import olefile

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'
o = olefile.OleFileIO(BASE)

for stream in ['VBA/Function_and_Subs', 'VBA/ThisWorkbook', 'VBA/dir']:
    raw = o.openstream(stream).read()
    print('==', stream, 'raw', len(raw), 'first bytes', raw[:6].hex())
    # check signature bits 12-14 == 0b011 for first few chunk headers
    for off in range(1, min(len(raw) - 1, 12)):
        h = struct.unpack('<H', raw[off:off + 2])[0]
        sig = (h >> 12) & 0x7
        if sig == 3:
            print('   candidate chunk hdr at off %d: %04x flag=%d size=%d' % (
                off, h, (h >> 15) & 1, h & 0xFFF))
    # walk chunk chain with data_size = size_field + delta
    for delta in (-2, -1, 0, +1):
        pos = 1
        n = len(raw)
        nch = 0
        spans = []
        ok = True
        while pos < n:
            if pos + 2 > n:
                ok = False
                break
            h = struct.unpack('<H', raw[pos:pos + 2])[0]
            if ((h >> 12) & 0x7) != 3:
                ok = False
                break
            ds = (h & 0xFFF) + delta
            if ds <= 0:
                ok = False
                break
            pos += 2 + ds
            nch += 1
            if nch > 100:
                ok = False
                break
        print('   delta=%+d -> chunks=%d endpos=%d/%d %s' % (
            delta, nch, pos, n, 'EXACT' if pos == n else 'off by %d' % (n - pos)))
    print()
