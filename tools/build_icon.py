"""Dessine data/icone.ico."""
from pathlib import Path

from PIL import Image, ImageDraw

im = Image.new("RGBA", (512, 512))
d = ImageDraw.Draw(im)
d.rounded_rectangle((16, 16, 496, 496), 110, fill="#0f766e")
d.rounded_rectangle((96, 120, 416, 392), 34, fill="white")
d.ellipse((206, 170, 306, 270), fill="#0f766e")
d.pieslice((156, 286, 356, 486), 180, 360, fill="#0f766e")
d.rectangle((96, 392, 416, 500), fill="#0f766e")
im.save(Path(__file__).resolve().parent.parent / "photos_trought/data/icone.ico",
        sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
