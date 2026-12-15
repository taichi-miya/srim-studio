"""PE ファイルの import 表（DLL 名）を列挙し、システムに存在するか確認する（読むだけ）。"""
import os, struct, sys

d = open(sys.argv[1], "rb").read()
pe = struct.unpack_from("<I", d, 0x3C)[0]
nsec = struct.unpack_from("<H", d, pe + 6)[0]
osz = struct.unpack_from("<H", d, pe + 20)[0]
opt = pe + 24
magic = struct.unpack_from("<H", d, opt)[0]
dd = opt + (96 if magic == 0x10B else 112)
imp_rva = struct.unpack_from("<I", d, dd + 8)[0]
secs = []
for i in range(nsec):
    o = opt + osz + i * 40
    vs, va, rs, rp = struct.unpack_from("<IIII", d, o + 8)
    secs.append((va, max(vs, rs), rp))
def off(rva):
    for va, sz, rp in secs:
        if va <= rva < va + sz:
            return rva - va + rp
def cstr(o):
    return d[o:d.index(b"\0", o)].decode("latin-1")
o = off(imp_rva)
while True:
    oft, _, _, name, _ = struct.unpack_from("<IIIII", d, o)
    if not name:
        break
    n = cstr(off(name))
    found = [p for p in (r"C:\Windows\SysWOW64", r"C:\Windows\System32") if os.path.exists(os.path.join(p, n))]
    print(n, "OK" if found else "MISSING", found[:1])
    o += 20
