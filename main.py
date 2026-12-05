"""Validate the bundled RGB newspaper PNG and emit its original bytes offline."""

import os
from pathlib import Path
import struct
import zlib


def validate_png(data):
    """Require a complete 1024-square, 8-bit RGB PNG within one MiB."""
    if len(data) > 1_048_576 or data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Invalid PNG signature or file size')
    offset = 8
    header_seen = False
    pixels_seen = False
    pixels_ended = False
    compressed = bytearray()
    while offset < len(data):
        if len(data) - offset < 12:
            raise ValueError('Truncated PNG chunk')
        length = struct.unpack_from('>I', data, offset)[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if length > 0x7fffffff or end > len(data):
            raise ValueError('Invalid chunk length')
        if any(not (65 <= c <= 90 or 97 <= c <= 122) for c in kind) or kind[2] & 32:
            raise ValueError('Invalid chunk type')
        payload = data[offset + 8:end - 4]
        expected_crc = struct.unpack_from('>I', data, end - 4)[0]
        if zlib.crc32(kind + payload) & 0xffffffff != expected_crc:
            raise ValueError('PNG checksum mismatch')
        if not header_seen and kind != b'IHDR':
            raise ValueError('IHDR must be first')
        if kind == b'IHDR':
            if header_seen or length != 13:
                raise ValueError('Invalid or repeated IHDR')
            fields = struct.unpack('>IIBBBBB', payload)
            if fields != (1024, 1024, 8, 2, 0, 0, 0):
                raise ValueError('Expected 1024x1024 noninterlaced 8-bit RGB')
            header_seen = True
        elif kind == b'IDAT':
            if pixels_ended:
                raise ValueError('IDAT chunks must be consecutive')
            pixels_seen = True
            compressed.extend(payload)
        elif kind == b'IEND':
            if length or not pixels_seen or end != len(data):
                raise ValueError('Invalid IEND or trailing data')
            break
        elif not kind[0] & 32:
            raise ValueError('Unsupported critical chunk')
        if pixels_seen and kind != b'IDAT':
            pixels_ended = True
        offset = end
    else:
        raise ValueError('Missing IEND')

    # Bound inflation to the exact scanline budget plus one overrun byte.
    scanline_size = 1 + 1024 * 3
    expected_size = scanline_size * 1024
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(compressed, expected_size + 1)
    except zlib.error as error:
        raise ValueError('Invalid image compression') from error
    if (len(raw) != expected_size or not decoder.eof
            or decoder.unused_data or decoder.unconsumed_tail):
        raise ValueError('Incomplete or excess image data')
    if any(raw[row * scanline_size] > 4 for row in range(1024)):
        raise ValueError('Invalid PNG row filter')


def main():
    # Read one byte beyond the cap so oversized inputs fail without loading them all.
    with Path(__file__).with_name('entry.png').open('rb') as source:
        image_bytes = source.read(1_048_577)
    validate_png(image_bytes)
    output_dir = Path(os.environ.get('MAKEFUN_OUTPUT_DIR', '/output'))
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'entry.png').write_bytes(image_bytes)


if __name__ == '__main__':
    main()
