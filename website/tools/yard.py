"""Build the synthetic yard comparison from the desktop practice example.

Run from the repo root with .venv/Scripts/python.exe -B website/tools/yard.py.
YRD1 stores a four-byte ASCII signature followed by two 384 x 256 row-major
planes, March then April. Rows run down from the top of the illustration.
Each little-endian uint16 stores millimeters above 100 m on the fictional
yard benchmark. The valid range is 0 through 15,000 inclusive. No missing
samples are permitted. Each cell averages a 4 x 4 block of 0.1 m pixels
before rounding to nearest mm (ties to even). The storage error is at most
0.5 mm per mean or 1 mm in a difference, not a bound on subcell variation.
"""
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import training

PUBLIC = ROOT / 'website' / 'public'


def encode(plane):
    if plane.shape != (1024, 1536) or training.DX != .1:
        raise ValueError('YRD1 requires the original synthetic grid.')
    if not np.all((plane >= 100) & (plane <= 115)):
        raise ValueError('Missing or out-of-range synthetic height.')
    means = plane.reshape(256, 4, 384, 4).mean(axis=(1, 3), dtype=np.float64)
    return np.rint((means - 100) * 1000).astype('<u2').tobytes()


def main():
    arrays = training.surfaces()
    binary = b'YRD1' + encode(arrays[0]) + encode(arrays[1])
    march = training.illustration(arrays, earlier=True)
    PUBLIC.mkdir(exist_ok=True)
    march.save(PUBLIC / 'synthetic-march.jpg', 'JPEG', quality=88)
    training.illustration(arrays).save(PUBLIC / 'synthetic-yard.jpg', 'JPEG', quality=88)
    (PUBLIC / 'yard-surfaces.bin').write_bytes(binary)


if __name__ == '__main__':
    main()
