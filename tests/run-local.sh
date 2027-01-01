#!/usr/bin/env bash
# Test local : photos JPEG générées, config de test (PIN 246813), serveur PHP intégré.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 - <<'PY'
import os
from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational
base = 'tests/photos'
folders = {'2025/Vacances': (30,120,200), '2024': (200,120,30), 'Famille': (60,170,90)}
for folder, color in folders.items():
    os.makedirs(os.path.join(base, folder), exist_ok=True)
    for i in range(1, 7):
        img = Image.new('RGB', (1600, 1200), color)
        d = ImageDraw.Draw(img)
        d.rectangle([100, 100, 100 + i*120, 300], fill=(255,255,255))
        d.text((120, 500), f'{folder} - photo {i}', fill=(255,255,255))
        img.save(os.path.join(base, folder, f'IMG_{i:04d}.jpg'), quality=88)
# Les 8 orientations EXIF : une fois tournées, toutes doivent montrer la même
# photo en portrait, bande blanche en haut et carré rouge en haut à gauche.
O = Image.Transpose
inverse = {1: None, 2: O.FLIP_LEFT_RIGHT, 3: O.ROTATE_180, 4: O.FLIP_TOP_BOTTOM,
           5: O.TRANSPOSE, 6: O.ROTATE_90, 7: O.TRANSVERSE, 8: O.ROTATE_270}
os.makedirs(os.path.join(base, 'Orientations'), exist_ok=True)
upright = Image.new('RGB', (1500, 2000), (60, 90, 160))
d = ImageDraw.Draw(upright)
d.rectangle([0, 0, 1500, 300], fill=(255, 255, 255))
d.rectangle([0, 0, 300, 300], fill=(220, 30, 30))
for n, op in inverse.items():
    exif = Image.Exif()
    exif[0x0112] = n
    img = upright if op is None else upright.transpose(op)
    img.save(os.path.join(base, 'Orientations', f'orientation_{n}.jpg'), quality=88, exif=exif)
# Photo avec toutes les métadonnées affichées par le panneau d'informations
exif = Image.Exif()
exif.update({0x0112: 6, 0x010F: 'Marque', 0x0110: 'Appareil fictif', 0x013B: 'Camille Exemple',
             0x010E: 'Coucher de soleil sur la tour'})
exif.get_ifd(0x8769).update({0x9003: '2024:07:14 18:32:05', 0x829A: IFDRational(1, 250), 0x829D: IFDRational(28, 10), 0x8827: 400,
                             0x920A: IFDRational(50, 1), 0xA405: 75, 0x9209: 1, 0xA434: 'AF-S NIKKOR 50mm f/1.8G'})
exif.get_ifd(0x8825).update({1: 'N', 2: (48.0, 51.0, 30.24), 3: 'E', 4: (2.0, 17.0, 40.2)})
upright.transpose(O.ROTATE_90).save(os.path.join(base, 'Orientations', 'toutes_infos.jpg'), quality=88, exif=exif)
# HEIC avec aperçu Synology Photos (seul le bloc EXIF du faux HEIC est réel)
heic = os.path.join(base, 'Telephone', 'avec_apercu.heic')
preview = os.path.join(base, 'Telephone', '@eaDir', 'avec_apercu.heic')
os.makedirs(preview, exist_ok=True)
phone = Image.Exif()
phone.update({0x010F: 'Marque', 0x0110: 'Telephone'})
phone.get_ifd(0x8769).update({0x9003: '2026:12:30 10:15:00', 0x829D: IFDRational(18, 10)})
open(heic, 'wb').write(b'\0\0\0\x18ftypheic' + b'\0' * 64 + phone.tobytes() + b'\0' * 64)
upright.resize((960, 1280)).save(os.path.join(preview, 'SYNOPHOTO_THUMB_XL.jpg'), quality=88)
# Format non supporté pour vérifier le message propre
open(os.path.join(base, '2024', 'IMG_9999.heic'), 'wb').write(b'not-a-real-heic')
print('photos de test générées')
PY

./tools/build-nas-app.sh
mkdir -p dist/nas-app/cache
PIN_HASH=$(php tools/make-pin-hash.php 246813 | sed -E "s/.*'pin_hash' => '([^']+)'.*/\1/")
cat > dist/nas-app/config.php <<EOF
<?php
return [
    'photos_dir' => __DIR__ . '/../../tests/photos',
    'cache_dir' => __DIR__ . '/cache',
    'pin_hash' => '$PIN_HASH',
    'session_days' => 30,
];
EOF
echo "Serveur de test : http://127.0.0.1:8088/  (PIN : 246813)"
php -S 127.0.0.1:8088 -t dist/nas-app
