"""The same invoices printed and scanned: a clean scan, a crooked photo and a poor copy. Needs invoice-lens[scans]."""

from __future__ import annotations

import io
import random
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from generate import UNSEEN, dataset
from legible.document import images
from PIL import Image, ImageFilter
from run_evals import same

from invoice_lens.extract import read_file
from invoice_lens.model import FIELDS
from invoice_lens.pipeline import process


def damage(image: Image.Image, kind: str, rng: random.Random, noise: np.random.Generator) -> Image.Image:
    if kind == "clean scan":
        return image
    scale, blur, grain, quality = (0.67, 0.8, 0, 40) if kind == "crooked photo" else (0.5, 0.8, 12, 35)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)
    image = image.rotate(rng.uniform(-3, 3), Image.Resampling.BICUBIC, fillcolor="white")
    data = np.asarray(image.filter(ImageFilter.GaussianBlur(blur)), np.float32)
    data = data * (0.85 if grain else 1) + noise.normal(0, grain, (*data.shape[:2], 1))
    out = io.BytesIO()
    Image.fromarray(data.clip(0, 255).astype(np.uint8)).save(out, "JPEG", quality=quality)
    return Image.open(out)


def main() -> int:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    rng, noise = random.Random(1), np.random.default_rng(1)
    table, slipped = defaultdict(lambda: [0, 0, 0, 0]), defaultdict(int)
    with tempfile.TemporaryDirectory() as folder:
        for path, layout, truth, _ in dataset(Path(folder), count):
            if layout in UNSEEN and layout != "E":
                continue
            page = next(images(path))[1]
            for kind in ("clean scan", "crooked photo", "poor copy"):
                scan = Path(folder) / "scan.png"
                damage(page, kind, rng, noise).save(scan)
                result = process(read_file(scan))
                right, row = same(result.invoice, truth), table[kind]
                row[0] += 1
                row[1] += right
                row[2] += not result.problems
                if not result.problems and not right:
                    row[3] += 1
                    for f in FIELDS:
                        slipped[f] += getattr(result.invoice, f) != getattr(truth, f)
    print("| Paper | Invoices | Read right | Approved | Approved with an error |\n|---|---|---|---|---|")
    for kind, row in table.items():
        print(f"| {kind} | " + " | ".join(map(str, row)) + " |")
    print("\nFields with the errors that were approved:", {k: v for k, v in slipped.items() if v} or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
