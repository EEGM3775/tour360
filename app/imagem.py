"""GPS de celular erra metros dentro de casa e o motor confiaria nele. Aqui ele é escondido."""

from __future__ import annotations

GPS, IGNORADA = 0x8825, 0x8826  # etiqueta do bloco GPS no EXIF; a segunda não tem significado


def sem_gps(jpg: bytes) -> bytes:
    """Devolve o mesmo JPEG com o ponteiro do GPS desativado; pixels e demais dados ficam intactos."""
    if jpg[:2] != b"\xff\xd8":
        return jpg
    i = 2
    while i + 4 <= len(jpg) and jpg[i] == 0xFF and jpg[i + 1] != 0xDA:
        tam = int.from_bytes(jpg[i + 2 : i + 4], "big")
        if jpg[i + 1] == 0xE1 and jpg[i + 4 : i + 10] == b"Exif\0\0":
            tiff, fim = i + 10, i + 2 + tam
            ordem = "little" if jpg[tiff : tiff + 2] == b"II" else "big"
            ifd = tiff + int.from_bytes(jpg[tiff + 4 : tiff + 8], ordem)
            if ifd + 2 > fim:
                return jpg
            for k in range(int.from_bytes(jpg[ifd : ifd + 2], ordem)):
                e = ifd + 2 + 12 * k
                if e + 12 <= fim and int.from_bytes(jpg[e : e + 2], ordem) == GPS:
                    return jpg[:e] + IGNORADA.to_bytes(2, ordem) + jpg[e + 2 :]
            return jpg
        i += 2 + tam
    return jpg
