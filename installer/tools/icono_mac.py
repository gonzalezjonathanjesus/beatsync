"""Genera app/assets/beatsync.icns (ícono de Mac) con el mismo diseño que el de Windows,
respetando la grilla de íconos de macOS (cuerpo de 824 px dentro de 1024, con sombra)."""
import os
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "..", "app", "assets")
SS = 4                      # supersampling
N = 1024 * SS
BODY, OFF, RAD = 824 * SS, 100 * SS, 185 * SS
k = BODY / 240              # coordenadas del diseño original (256 px, cuerpo de 8 a 248)


def T(x, y):
    return OFF + (x - 8) * k, OFF + (y - 8) * k


def main():
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    # sombra
    sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([OFF, OFF + 12 * SS, OFF + BODY, OFF + BODY + 12 * SS], RAD, fill=(0, 0, 0, 90))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(14 * SS)))
    # cuerpo con degradé vertical grafito
    grad = Image.new("RGBA", (1, BODY))
    for y in range(BODY):
        t = y / (BODY - 1)
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip((52, 49, 42), (32, 30, 25))) + (255,))
    grad = grad.resize((BODY, BODY))
    mask = Image.new("L", (BODY, BODY), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, BODY - 1, BODY - 1], RAD, fill=255)
    img.paste(grad, (OFF, OFF), mask)
    d = ImageDraw.Draw(img)
    # borde sutil de luz arriba
    d.rounded_rectangle([OFF, OFF, OFF + BODY - 1, OFF + BODY - 1], RAD, outline=(255, 255, 255, 18), width=3 * SS)

    def bar(x, y0, y1, color, w=13):
        (a, b), (c, e) = T(x, y0), T(x + w, y1)
        d.rounded_rectangle([a, b, c, e], (c - a) / 2, fill=color)

    grey, cream = (128, 124, 115, 255), (233, 226, 212, 255)
    bar(44, 115, 149, grey)
    bar(64, 109, 155, grey)
    for x, y0, y1 in ((104, 54, 210), (124, 76, 188), (144, 93, 171), (164, 106, 158),
                      (184, 65, 199), (204, 89, 175), (224, 104, 160)):
        bar(x, y0, y1, cream)
    amber = (240, 176, 63, 255)
    (a, b), (c, e) = T(84, 40), T(97, 216)
    d.rounded_rectangle([a, b, c, e], 6 * k / 2, fill=amber)
    d.polygon([T(84, 40), T(120, 40), T(97, 63), T(84, 63)], fill=amber)

    img = img.resize((1024, 1024), Image.LANCZOS)
    img.save(os.path.join(ASSETS, "beatsync-1024.png"))
    img.save(os.path.join(ASSETS, "beatsync.icns"),
             sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])


if __name__ == "__main__":
    main()
