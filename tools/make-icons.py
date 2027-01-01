#!/usr/bin/env python3
"""Génère les icônes placeholder du lanceur webOS (webos/icon.png 80x80,
webos/largeIcon.png 130x130). Les PNG ne sont pas versionnés : relancez ce
script avant ares-package. Remplacez-les par vos propres icônes si vous voulez.
Requiert Pillow : pip install Pillow
"""
import os
from PIL import Image, ImageDraw

ROOT = os.path.join(os.path.dirname(__file__), '..', 'webos')
for name, size in [('icon.png', 80), ('largeIcon.png', 130)]:
    img = Image.new('RGB', (size, size), (11, 14, 19))
    d = ImageDraw.Draw(img)
    m = size // 8
    d.rounded_rectangle([m, m, size - m, size - m], radius=size // 10,
                        outline=(77, 163, 255), width=max(3, size // 20))
    d.ellipse([size * 0.62, size * 0.22, size * 0.78, size * 0.38], fill=(255, 200, 80))
    d.polygon([(m * 1.4, size - m * 1.4), (size * 0.42, size * 0.45),
               (size * 0.62, size - m * 1.4)], fill=(90, 180, 120))
    d.polygon([(size * 0.45, size - m * 1.4), (size * 0.68, size * 0.55),
               (size - m * 1.4, size - m * 1.4)], fill=(60, 140, 200))
    img.save(os.path.join(ROOT, name))
    print(name, size)
