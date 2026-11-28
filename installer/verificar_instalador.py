"""Comprueba que Inno Setup terminó de escribir el instalador.

Al final de la compilación, ISCC reemplaza la tabla de arranque (recurso RCDATA 11111) que viene llena
de 'x'. Si algo bloquea el .exe en ese momento (casi siempre el antivirus revisando el archivo recién
creado), queda la tabla sin completar y Windows dice "The setup files are corrupted".
Uso: python verificar_instalador.py dist\\BeatSync-Setup-x.y.z.exe   → código 0 si está bien.
"""
import struct
import sys


def check(path: str) -> str | None:
    b = open(path, "rb").read()
    if b[:2] != b"MZ":
        return "no es un ejecutable"
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    nsec = struct.unpack_from("<H", b, pe + 6)[0]
    optsz = struct.unpack_from("<H", b, pe + 20)[0]
    opt = pe + 24
    dd = opt + (96 if struct.unpack_from("<H", b, opt)[0] == 0x10B else 112)
    res_rva = struct.unpack_from("<I", b, dd + 16)[0]
    secs = []
    for i in range(nsec):
        o = opt + optsz + 40 * i
        vs, va, rs, rp = struct.unpack_from("<IIII", b, o + 8)
        secs.append((va, max(vs, rs), rp))

    def r2o(rva):
        for va, size, rp in secs:
            if va <= rva < va + size:
                return rva - va + rp
        raise ValueError("RVA fuera de las secciones")

    base = r2o(res_rva)
    found = []

    def walk(off, path):
        nn, ni = struct.unpack_from("<HH", b, off + 12)
        for k in range(nn + ni):
            idn, ptr = struct.unpack_from("<II", b, off + 16 + 8 * k)
            if ptr & 0x80000000:
                walk(base + (ptr & 0x7FFFFFFF), path + [idn])
            else:
                rva, size = struct.unpack_from("<II", b, base + ptr)
                if path[:2] == [10, 11111]:
                    found.append(b[r2o(rva):r2o(rva) + size])

    walk(base, [])
    if not found:
        return "no encontré la tabla de arranque"
    if found[0].count(b"x") > len(found[0]) // 2:
        return "Inno Setup no terminó de escribir el instalador (tabla de arranque sin completar)"
    if "BeatSync".encode("utf-16le") not in b[:base + 200000]:
        return "faltan los datos de versión del instalador"
    return None


if __name__ == "__main__":
    err = check(sys.argv[1])
    print("Instalador verificado: OK" if not err else "INSTALADOR ROTO: " + err)
    sys.exit(1 if err else 0)
