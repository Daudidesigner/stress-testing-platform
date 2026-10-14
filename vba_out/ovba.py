import struct, sys
import olefile

BASE = r'C:\Users\witty\OneDrive\Desktop\stress testing platform\vba_out\vbaProject.bin'


def decompress_chunk(chunk):
    """Decompress one MS-OVBA compressed chunk; returns list of bytes."""
    out = []
    pos = 0
    n = len(chunk)
    while pos < n:
        flag = chunk[pos]
        pos += 1
        for bit in range(8):
            if pos >= n:
                break
            if flag & (1 << bit):
                if pos + 2 > n:
                    break
                token = chunk[pos] | (chunk[pos + 1] << 8)
                pos += 2
                bit_count = (token & 0x0FFF) + 3
                offset = (token >> 12) + 1
                # copy from sliding window within this chunk
                for _ in range(bit_count):
                    out.append(out[len(out) - offset])
            else:
                out.append(chunk[pos])
                pos += 1
    return out


def decompress(data, variant=0):
    out = bytearray()
    assert data[0] == 0x01, hex(data[0])
    pos = 1
    n = len(data)
    chunks = 0
    while pos + 2 <= n:
        header = struct.unpack('<H', data[pos:pos + 2])[0]
        pos += 2
        is_comp = bool(header & 0x8000)
        size_field = header & 0x0FFF
        data_size = size_field if variant == 0 else size_field + 1
        chunk = data[pos:pos + data_size]
        if len(chunk) < data_size:
            print('  !! short chunk at pos', pos - 2, 'want', data_size, 'got', len(chunk))
            chunk = data[pos:]
            data_size = len(chunk)
        pos += data_size
        chunks += 1
        if is_comp:
            # NOTE: window is per-chunk in spec-dialect used by MS; use global out
            out.extend(decompress_chunk(chunk))
        else:
            out.extend(chunk)
    return bytes(out), pos, chunks


o = olefile.OleFileIO(BASE)
for stream in ['VBA/Function_and_Subs', 'VBA/ThisWorkbook', 'VBA/Sheet5', 'VBA/dir']:
    raw = o.openstream(stream).read()
    for variant in (0, 1):
        try:
            res, endpos, nch = decompress(raw, variant)
        except Exception as e:
            print(stream, 'variant', variant, 'ERR', e)
            continue
        ok = 'FULL-CONSUMED' if endpos == len(raw) else 'leftover=%d' % (len(raw) - endpos)
        txt = res.decode('cp1252', 'replace')
        print('%-26s variant=%d raw=%-6d out=%-6d chunks=%-4d %s  tail=%r' % (
            stream, variant, len(raw), len(res), nch, ok, txt[-40:]))
    print()
