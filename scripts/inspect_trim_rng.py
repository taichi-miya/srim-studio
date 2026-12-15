"""TRIM.exe が VB ランタイム（MSVBVM50.DLL）のどの関数を呼ぶかを、PE の import 表から調べる（乱数の出どころの確認）。

使い方: python scripts/inspect_trim_rng.py <TRIM.exe> <MSVBVM50.DLL>
VB の実行ファイルは rtc* を序数（ordinal）で import するので、名前は DLL の export 表から引く。
Rnd は rtcRandomNext、Randomize は rtcRandomize。
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path


def _sections(b: bytes):
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    nsec = struct.unpack_from("<H", b, pe + 6)[0]
    opt = struct.unpack_from("<H", b, pe + 20)[0]
    magic = struct.unpack_from("<H", b, pe + 24)[0]
    dd = pe + 24 + (96 if magic == 0x10B else 112)
    secs = []
    for i in range(nsec):
        o = pe + 24 + opt + 40 * i
        vsize, va, rsize, rptr = struct.unpack_from("<IIII", b, o + 8)
        secs.append((va, max(vsize, rsize), rptr))
    return dd, secs


def _off(secs, rva: int) -> int:
    for va, size, rptr in secs:
        if va <= rva < va + size:
            return rva - va + rptr
    raise ValueError(hex(rva))


def _cstr(b: bytes, o: int) -> str:
    return b[o:b.index(b"\0", o)].decode("latin-1")


def exports(path: Path) -> dict[int, str]:
    b = path.read_bytes()
    dd, secs = _sections(b)
    rva = struct.unpack_from("<I", b, dd)[0]
    o = _off(secs, rva)
    base, nfun, nname, afun, aname, aord = struct.unpack_from("<IIIIII", b, o + 16)
    out = {}
    for i in range(nname):
        nrva = struct.unpack_from("<I", b, _off(secs, aname) + 4 * i)[0]
        ordi = struct.unpack_from("<H", b, _off(secs, aord) + 2 * i)[0]
        out[ordi + base] = _cstr(b, _off(secs, nrva))
    return out


def imports(path: Path) -> dict[str, list]:
    b = path.read_bytes()
    dd, secs = _sections(b)
    rva = struct.unpack_from("<I", b, dd + 8)[0]
    o = _off(secs, rva)
    out = {}
    while True:
        oft, _, _, name, ft = struct.unpack_from("<IIIII", b, o)
        if name == 0:
            break
        dll = _cstr(b, _off(secs, name))
        lst = []
        p = _off(secs, oft or ft)
        while True:
            v = struct.unpack_from("<I", b, p)[0]
            if v == 0:
                break
            lst.append(("ord", v & 0xFFFF) if v & 0x80000000 else ("name", _cstr(b, _off(secs, v) + 2)))
            p += 4
        out[dll] = lst
        o += 20
    return out


def main() -> int:
    exe, dll = Path(sys.argv[1]), Path(sys.argv[2])
    ex = exports(dll)
    for d, lst in imports(exe).items():
        names = [ex.get(v, f"#{v}") if k == "ord" else v for k, v in lst]
        rnd = [n for n in names if "Random" in n or n in ("rtcRandomNext", "rtcRandomize")]
        print(f"{d}: {len(names)} 関数, 乱数関係: {rnd or 'なし'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
