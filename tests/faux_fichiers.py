"""Textes écrits dans un fichier de photo comme le fait Synology Photos, pour le faux serveur des tests.

JPEG : description dans l'EXIF, l'IPTC et le XMP, mots-clés dans l'IPTC et le XMP. PNG : les deux dans un bloc XMP.
Autres types : fichier inchangé. Endroits vérifiés sur un vrai Synology Photos ; forme exacte du XMP supposée. L'image et les données placées après elle ne sont jamais touchées.
"""
import io
import os
import struct
import zlib
from xml.sax.saxutils import escape

XMP = b'http://ns.adobe.com/xap/1.0/\0'
EXTENDED = b'http://ns.adobe.com/xmp/extension/\0'
EXIF = b'Exif\0\0'
IPTC = b'Photoshop 3.0\0'
PNG = b'\x89PNG\r\n\x1a\n'
PNG_XMP = b'XML:com.adobe.xmp\0\0\0\0\0'


def xmp(description='', tags=(), more=''):
    """Bloc XMP ; more : autres balises, par exemple les repères d'une photo animée."""
    texts = f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{escape(description)}</rdf:li></rdf:Alt></dc:description>' if description else ''
    words = f'<dc:subject><rdf:Bag>{"".join(f"<rdf:li>{escape(t)}</rdf:li>" for t in tags)}</rdf:Bag></dc:subject>' if tags else ''
    return ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            f'<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">{texts}{words}{more}</rdf:Description></rdf:RDF></x:xmpmeta>').encode()


def split_jpeg(data):
    """(segments avant l'image, image et tout ce qui la suit) ; un segment : (marqueur, contenu)."""
    assert data[:2] == b'\xff\xd8'
    at, segments = 2, []
    while data[at + 1] != 0xDA:
        size = struct.unpack('>H', data[at + 2:at + 4])[0]
        segments.append((data[at + 1], data[at + 4:at + 2 + size]))
        at += 2 + size
    return segments, data[at:]


def join_jpeg(segments, image):
    return b'\xff\xd8' + b''.join(bytes((0xFF, marker)) + struct.pack('>H', len(body) + 2) + body for marker, body in segments) + image


def split_png(data):
    at, chunks = 8, []
    while at < len(data) and (not chunks or chunks[-1][0] != b'IEND'):
        size = struct.unpack('>I', data[at:at + 4])[0]
        chunks.append((data[at + 4:at + 8], data[at + 8:at + 8 + size]))
        at += 12 + size
    return chunks, data[at:]


def join_png(chunks, rest):
    return PNG + b''.join(struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body)) for kind, body in chunks) + rest


def iptc(fields):
    """fields : [(numéro, texte)], dans la partie 2 ; 1:90 annonce l'UTF-8."""
    block = b'\x1c\x01\x5a\0\x03\x1b%G'
    block += b''.join(b'\x1c\x02' + bytes((number,)) + struct.pack('>H', len(text.encode())) + text.encode() for number, text in fields)
    return IPTC + b'8BIM\x04\x04\0\0' + struct.pack('>I', len(block)) + block + b'\0' * (len(block) % 2)


def read_iptc(segments):
    """Champs [(numéro, texte)] de la partie 2."""
    found = []
    for marker, body in segments:
        at = body.find(b'8BIM\x04\x04') if marker == 0xED and body.startswith(IPTC) else -1
        if at < 0:
            continue
        size = struct.unpack('>I', body[at + 8:at + 12])[0]
        block, at = body[at + 12:at + 12 + size], 0
        while block[at:at + 1] == b'\x1c':
            size = struct.unpack('>H', block[at + 3:at + 5])[0]
            if block[at + 1] == 2:
                found.append((block[at + 2], block[at + 5:at + 5 + size].decode('utf-8', 'replace')))
            at += 5 + size
    return found


def with_exif_text(body, text):
    """EXIF avec cette description ; tous les autres champs gardés."""
    from PIL import Image
    exif = Image.Exif()
    if body:
        exif.load(body)
        for pointer in (0x8769, 0x8825):
            exif.get_ifd(pointer)
    if text:
        exif[0x010E] = text.encode()
    elif 0x010E in exif:
        del exif[0x010E]
    return exif.tobytes()


def write_texts(path, description, tags):
    """Remplace la description et les mots-clés. Comme un logiciel qui ne garderait que ce qu'il connaît :
    un mot-clé présent seulement dans le fichier est perdu, sauf s'il est dans « tags »."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:2] == b'\xff\xd8':
        segments, image = split_jpeg(data)
        exif = next((body for marker, body in segments if marker == 0xE1 and body.startswith(EXIF)), b'')
        others = [(number, text) for number, text in read_iptc(segments) if number not in (25, 120)]
        kept = [(m, b) for m, b in segments if not (m == 0xE1 and b.startswith((EXIF, XMP))) and not (m == 0xED and b.startswith(IPTC))]
        new = [(0xE1, with_exif_text(exif, description))]
        new = [(m, b if b.startswith(EXIF) else EXIF + b) for m, b in new]
        fields = others + ([(120, description)] if description else []) + [(25, tag) for tag in tags]
        if fields:
            new.append((0xED, iptc(fields)))
        if description or tags:
            new.append((0xE1, XMP + xmp(description, tags)))
        first = 1 if kept and kept[0][0] == 0xE0 else 0
        data = join_jpeg(kept[:first] + new + kept[first:], image)
    elif data[:8] == PNG:
        chunks, rest = split_png(data)
        chunks = [c for c in chunks if not (c[0] == b'iTXt' and c[1].startswith(b'XML:com.adobe.xmp'))]
        if description or tags:
            chunks.insert(1, (b'iTXt', PNG_XMP + xmp(description, tags)))
        data = join_png(chunks, rest)
    else:
        return False
    with open(path + '.partiel', 'wb') as f:
        f.write(data)
    os.replace(path + '.partiel', path)
    return True


def read_texts(path):
    """Ce que contient vraiment le fichier : {exif, iptc, tags, xmp}."""
    from PIL import Image
    with open(path, 'rb') as f:
        data = f.read()
    found = {'exif': '', 'iptc': '', 'tags': [], 'xmp': ''}
    if data[:2] == b'\xff\xd8':
        segments, _ = split_jpeg(data)
        fields = read_iptc(segments)
        text = Image.open(io.BytesIO(data)).getexif().get(0x010E, '')
        found['exif'] = text.decode() if isinstance(text, bytes) else text.encode('latin-1', 'replace').decode('utf-8', 'replace')
        found['iptc'] = ''.join(text for number, text in fields if number == 120)
        found['tags'] = [text for number, text in fields if number == 25]
        found['xmp'] = b''.join(b[len(XMP):] for m, b in segments if m == 0xE1 and b.startswith(XMP)).decode()
    elif data[:8] == PNG:
        found['xmp'] = b''.join(b[len(PNG_XMP):] for k, b in split_png(data)[0] if k == b'iTXt' and b.startswith(b'XML:com.adobe.xmp')).decode()
    return found


def image_data(path):
    """Ce qui ne doit jamais changer : image compressée, tables et données placées après l'image."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:2] == b'\xff\xd8':
        segments, image = split_jpeg(data)
        return [(m, b) for m, b in segments if m not in (0xE1, 0xED)], image
    if data[:8] == PNG:
        chunks, rest = split_png(data)
        return [c for c in chunks if c[0] != b'iTXt'], rest
    return data


def add_xmp(path, block, extended=False):
    """Ajoute un bloc XMP à un JPEG, par exemple celui d'une photo animée."""
    with open(path, 'rb') as f:
        segments, image = split_jpeg(f.read())
    body = EXTENDED + b'0' * 32 + struct.pack('>II', len(block), 0) + block if extended else XMP + block
    with open(path, 'wb') as f:
        f.write(join_jpeg(segments + [(0xE1, body)], image))


def add_tags(path, tags, caption=''):
    """Mots-clés et légende IPTC écrits par un autre logiciel."""
    with open(path, 'rb') as f:
        segments, image = split_jpeg(f.read())
    with open(path, 'wb') as f:
        f.write(join_jpeg(segments + [(0xED, iptc(([(120, caption)] if caption else []) + [(25, t) for t in tags]))], image))


def damage(path):
    """Change un octet de l'image compressée, comme une écriture ratée."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:2] == b'\xff\xd8':
        at = len(data) - len(split_jpeg(data)[1]) + 40
        data = data[:at] + bytes((data[at] ^ 1,)) + data[at + 1:]
    else:
        chunks, rest = split_png(data)
        data = join_png([(k, b[:-1] + bytes((b[-1] ^ 1,))) if k == b'IDAT' else (k, b) for k, b in chunks], rest)
    with open(path, 'wb') as f:
        f.write(data)
