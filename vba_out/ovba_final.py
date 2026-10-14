import struct
import olefile

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'


def decompress(raw, start=0):
    """Correct MS-OVBA 2.4.1 decompressor. Returns bytes."""
    assert raw[start] == 0x01
    out = bytearray()
    pos = start + 1
    n = len(raw)
    nch = 0
    while pos < n:
        h = struct.unpack('<H', raw[pos:pos + 2])[0]
        pos += 2
        flag = (h >> 15) & 1
        size = (h & 0x0FFF) + 1          # chunk data size
        chunk = raw[pos:pos + size]
        pos += size
        nch += 1
        if flag == 0:
            out.extend(chunk)
        else:
            p = 0
            m = len(chunk)
            while p < m:
                fl = chunk[p]
                p += 1
                for bit in range(8):
                    if p >= m:
                        break
                    if fl & (1 << bit):
                        if p + 2 > m:
                            break
                        tok = chunk[p] | (chunk[p + 1] << 8)
                        p += 2
                        cnt = (tok & 0x0FFF) + 3
                        off = (tok >> 12) + 1
                        for _ in range(cnt):
                            out.append(out[len(out) - off])
                    else:
                        out.append(chunk[p])
                        p += 1
    return bytes(out), nch


o = olefile.OleFileIO(BASE)


def find_container(raw):
    n = len(raw)
    cands = []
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
            cands.append((k, nch))
    return cands


# --- decompress dir ---
raw_dir = o.openstream('VBA/dir').read()
d_dir, nch = decompress(raw_dir, 0)
print('dir decompressed:', len(d_dir), 'bytes,', nch, 'chunks')

# --- parse dir records to get MODULEOFFSET (0x0031) and module names ---
pos = 0
records = []
while pos + 6 <= len(d_dir):
    rid = struct.unpack('<H', d_dir[pos:pos + 2])[0]
    rsize = struct.unpack('<I', d_dir[pos + 2:pos + 6])[0]
    data = d_dir[pos + 6:pos + 6 + rsize]
    records.append((rid, rsize, data))
    pos += 6 + rsize

print('\n--- dir records of interest ---')
modnames = []
modoffsets = []
for rid, rsize, data in records:
    if rid == 0x0019:
        ln = struct.unpack('<I', data[:4])[0]
        modnames.append(data[4:4 + ln].decode('cp1252', 'replace'))
    elif rid == 0x0031:
        modoffsets.append(struct.unpack('<I', data[:4])[0] if rsize >= 4 else None)
    elif rid in (0x0021, 0x0022):
        ln = struct.unpack('<I', data[:4])[0]
        print('  proc/doc name id=0x%04X: %r' % (rid, data[4:4 + ln].decode('cp1252', 'replace')))

print('\nmodule names in dir order:', modnames)
print('MODULEOFFSETs        :', modoffsets)
print('\npairs:')
for i, (nm, off) in enumerate(zip(modnames, modoffsets)):
    print('   %-24s offset=%s' % (nm, off))
