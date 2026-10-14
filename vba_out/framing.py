import struct
import olefile

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'
o = olefile.OleFileIO(BASE)

streams = ['VBA/Function_and_Subs', 'VBA/ThisWorkbook', 'VBA/Sheet5', 'VBA/dir']
for stream in streams:
    raw = o.openstream(stream).read()
    print('==', stream, 'raw', len(raw))
    best = []
    for delta in range(-4, 5):
        pos = 1
        n = len(raw)
        nch = 0
        flags = []
        ok = True
        while pos < n:
            if pos + 2 > n:
                ok = False
                break
            h = struct.unpack('<H', raw[pos:pos + 2])[0]
            ds = (h & 0xFFF) + delta
            if ds <= 0 or ds > 4200:
                ok = False
                break
            flags.append((h >> 15) & 1)
            pos += 2 + ds
            nch += 1
            if nch > 200:
                ok = False
                break
        print('   delta=%+d chunks=%-4d endpos=%-7d %s flags=%s' % (
            delta, nch, pos, 'EXACT' if pos == n and nch > 0 else 'off %d' % (n - pos),
            ''.join(map(str, flags[:14]))))
    print()
