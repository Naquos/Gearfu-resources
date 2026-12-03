#!/usr/bin/env python3
"""Render a still frame from Wakfu ANM animations and their texture atlases."""

import argparse
import io
import struct
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image


class Reader:
    def __init__(self, data):
        self.data = io.BytesIO(data)

    def read(self, fmt):
        size = struct.calcsize("<" + fmt)
        data = self.data.read(size)
        if len(data) != size:
            raise ValueError("Unexpected end of ANM file")
        values = struct.unpack("<" + fmt, data)
        return values[0] if len(values) == 1 else values

    def string(self):
        result = bytearray()
        while True:
            value = self.read("B")
            if not value:
                return result.decode("utf-8")
            result.append(value)

    def array(self, count_format, element_format):
        count = self.read(count_format)
        if not count:
            return ()
        data = self.data.read(count * struct.calcsize("<" + element_format))
        if len(data) != count * struct.calcsize("<" + element_format):
            raise ValueError("Unexpected end of ANM array")
        return struct.unpack("<" + str(count) + element_format, data)


def skip_action(r):
    kind, count = r.read("BB")
    if kind == 1:
        r.string()
        if count == 2:
            r.read("B")
    elif kind == 3:
        r.string()
    elif kind == 4:
        first = r.string()
        if first == "#optimized":
            n = (count - 1) // 2
            for _ in range(n):
                r.string()
            r.data.read(n)
        else:
            for _ in range(count - 1):
                r.string()
    elif kind == 8:
        for _ in range(count):
            r.string()
    elif kind == 9:
        r.read("i")
        for _ in range(count - 1):
            r.read("h")
    elif kind == 10:
        r.read("b")
    elif kind not in (2, 5, 6, 7):
        raise ValueError(f"Unknown animation action {kind}")


def load_animation(data):
    r = Reader(data)
    version = r.read("B")
    r.read("hB")
    if version & 2:
        flags = r.read("B")
        if flags & 1:
            r.read("f")
        if flags & 8:
            r.read("f")
        if flags & 2:
            for _ in range(r.read("H")):
                r.string()
        if flags & 4:
            for _ in range(r.read("B")):
                r.read("ii")
        if flags & 64:
            for _ in range(r.read("B")):
                r.string()
                r.read("i")
        if flags & 128:
            extension = r.read("i")
            if extension & 1:
                for _ in range(r.read("H")):
                    r.read("ib")
            if extension & 2:
                r.read("fff")
        for _ in range(r.read("H")):
            r.string()
            r.read("ih")
    textures = r.read("H")
    if textures == 1:
        r.string()
        r.read("i")
    elif textures:
        raise ValueError(f"Unsupported atlas count: {textures}")
    shapes = {}
    for _ in range(r.read("H")):
        shape_id, texture, top, left, bottom, right, width, height, x, y = r.read("hhHHHHHHff")
        if texture not in (0, -1):
            raise ValueError(f"Unsupported texture index: {texture}")
        shapes[shape_id] = (left, top, right, bottom, width, height, x, y)
    if not version & 16:
        raise ValueError("ANM file has no transform table")
    colors = r.array("I", "f")
    rotations = r.array("I", "f")
    translations = r.array("I", "f")
    for _ in range(r.read("I")):
        skip_action(r)
    sprites = {}
    for _ in range(r.read("H")):
        tag, sprite_id, flags = r.read("bhB")
        name = r.string() if flags & 64 else None
        r.read("ii")
        if tag == 1:
            payload = (r.read("h"), r.array("H", "h"))
        elif tag == 2:
            payload = (r.read("h"),)
        elif tag == 3:
            payload = (r.array("H", "h"), r.array("H", "h"))
        elif tag == 4:
            payload = (r.array("H", "i"), r.array("H", "h"), r.array("H", "h"))
        else:
            raise ValueError(f"Unknown sprite type {tag}")
        value_size = r.read("B")
        if value_size not in (1, 2, 4):
            raise ValueError(f"Unknown frame element size {value_size}")
        frames = r.array("I", {1: "B", 2: "H", 4: "I"}[value_size])
        sprites[sprite_id] = (name, tag, payload, frames)
    imports = {}
    for _ in range(r.read("H")):
        key = r.read("h")
        imports[key] = r.string()
        r.read("i")
    return shapes, sprites, (colors, rotations, translations), imports


def transformation(values, position, tables):
    colors, rotations, translations = tables
    tag = values[position]
    position += 1
    if tag > 15:
        raise ValueError(f"Unknown transform {tag}")
    mul = np.ones(4)
    add = np.zeros(4)
    if tag & 4:
        index = values[position]
        position += 1
        mul = np.array(colors[index:index + 4])
    if tag & 8:
        index = values[position]
        position += 1
        add = np.array(colors[index:index + 4])
    matrix = np.identity(3)
    if tag & 1:
        index = values[position]
        position += 1
        a, b, c, d = rotations[index:index + 4]
        matrix[:2, :2] = ((a, c), (b, d))
    if tag & 2:
        index = values[position]
        position += 1
        matrix[:2, 2] = translations[index:index + 2]
    return position, matrix, mul, add


def components(animation, sprite_id, frame):
    shapes, sprites, tables, imports = animation
    result = []

    def visit(identifier, matrix, mul, add, depth):
        if depth > 100:
            raise ValueError("Animation nesting exceeds 100 levels")
        if identifier in shapes:
            result.append((shapes[identifier], matrix, mul, add))
            return
        if identifier not in sprites:
            raise ValueError(f"Missing sprite {identifier} (import: {imports.get(identifier)})")
        _, tag, payload, values = sprites[identifier]
        if tag in (1, 2):
            ids, position = [payload[0]], 0
        elif tag == 3:
            ids, position = payload[0], 0
        else:
            positions, ids_table, actions = payload
            stride = 3 if actions else 2
            count = len(positions) // stride
            offset = (frame % count) * stride
            position, start = positions[offset:offset + 2]
            count = ids_table[start]
            ids = ids_table[start + 1:start + 1 + count]
        for child in ids:
            position, local, local_mul, local_add = transformation(values, position, tables)
            visit(child, matrix @ local, local_mul * mul, local_add * mul + add, depth + 1)

    visit(sprite_id, np.identity(3), np.ones(4), np.zeros(4), 0)
    if not result:
        raise ValueError("Selected frame contains no shapes")
    return result


def render(animation, atlas, sprite_id, frame, size):
    parts = components(animation, sprite_id, frame)
    corners = []
    for shape, matrix, _, _ in parts:
        _, _, _, _, w, h, x, y = shape
        corners.extend((matrix @ np.array([px, py, 1]))[:2] for px, py in
                       ((x, y), (x + w, y), (x, y + h), (x + w, y + h)))
    corners = np.array(corners)
    min_x, min_y = corners.min(axis=0)
    max_x, max_y = corners.max(axis=0)
    width, height = max_x - min_x, max_y - min_y
    if width <= 0 or height <= 0:
        raise ValueError("Empty frame bounds")
    scale = size * 0.88 / max(width, height)
    padding_x = (size - width * scale) / 2
    padding_y = (size - height * scale) / 2
    output = Image.new("RGBA", (size, size))
    for shape, matrix, mul, add in parts:
        left, top, right, bottom, w, h, x, y = shape
        atlas_width, atlas_height = atlas.size
        box = (round(left * atlas_width / 65535), round(top * atlas_height / 65535),
               round(right * atlas_width / 65535), round(bottom * atlas_height / 65535))
        image = atlas.crop(box).convert("RGBA")
        if not image.width or not image.height:
            raise ValueError("Empty atlas region")
        if not np.allclose(mul, 1) or not np.allclose(add, 0):
            pixels = np.asarray(image).astype(np.float32)
            pixels = np.clip(pixels * mul + 255 * add, 0, 255).astype(np.uint8)
            image = Image.fromarray(pixels)
        local = np.array([[w / image.width, 0, x],
                          [0, -h / image.height, y + h],
                          [0, 0, 1]])
        screen = np.array([[scale, 0, padding_x - min_x * scale],
                           [0, -scale, padding_y + max_y * scale],
                           [0, 0, 1]])
        inverse = np.linalg.inv(screen @ matrix @ local)
        transformed = image.transform((size, size), Image.Transform.AFFINE,
                                      tuple(inverse[:2].ravel()), resample=Image.Resampling.BICUBIC)
        output.alpha_composite(transformed)
    return output.transpose(Image.Transpose.FLIP_TOP_BOTTOM)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Wakfu contents/animations/npcs/npcs.jar")
    parser.add_argument("id", help="Monster graphic ID")
    parser.add_argument("--sprite", help="Exact animation name; list names if omitted")
    parser.add_argument("--frame", type=int, default=0)
    parser.add_argument("--output", type=Path, help="Output PNG")
    args = parser.parse_args()
    if args.frame < 0:
        parser.error("--frame must be non-negative")
    with zipfile.ZipFile(args.archive) as archive:
        animation = load_animation(archive.read(f"{args.id}.anm"))
        if not args.sprite:
            for sprite_id, (name, _, _, _) in animation[1].items():
                if name:
                    print(f"{sprite_id}: {name}")
            return
        matches = [key for key, value in animation[1].items() if value[0] == args.sprite]
        if len(matches) != 1:
            raise ValueError(f"Animation {args.sprite!r} matches {len(matches)} sprites")
        if args.output is None:
            parser.error("--output is required with --sprite")
        with Image.open(io.BytesIO(archive.read(f"Atlas/{args.id}_0.png"))) as atlas:
            image = render(animation, atlas, matches[0], args.frame, 600)
            image = image.resize((200, 200), Image.Resampling.LANCZOS)
            image.save(args.output)
        print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
