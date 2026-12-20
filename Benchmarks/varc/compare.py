"""Reproduce the VARC comparison from three clean FontTools source trees."""

import argparse
import gc
import hashlib
import itertools
import json
import logging
import platform
import statistics
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from time import perf_counter_ns
from zipfile import ZipFile

ARCHIVE_SHA256 = "50ed59ea2ca12a2e8cf46dae6b762a0967cbb3ab7d85c77279dccbc8e9b9163f"
FONTS = (
    "ttf-varc/notosanscjksc-varc.ttf",
    "otf-varc/notosanscjksc-varc.otf",
    "ttf-varc/notoserifcjkjp-varc.ttf",
    "otf-varc/notoserifcjkjp-varc.otf",
)
FIXTURES = (
    "ttLib/data/varc-ac00-ac01.ttf",
    "ttLib/data/varc-ac01-conditional.ttf",
    "ttLib/data/varc-6868.ttf",
    "ttLib/data/varc-static-gvar.ttf",
    "cffLib/data/varc-short-cff2.otf",
)
VARIANTS = ("base", "index", "both")


def check(font):
    from fontTools.pens.recordingPen import RecordingPen, RecordingPointPen

    digest = hashlib.sha256()
    count = 0
    locations = [{}]
    if "fvar" in font:
        locations.extend([{"wght": 0.5}, {"wght": 1.0}, {}])
    for loc in locations:
        gs = font.getGlyphSet(location=loc, normalized=True)
        assert list(gs) == font.getGlyphOrder()
        for name in gs:
            g = gs[name]
            pen, points = RecordingPen(), RecordingPointPen()
            g.draw(pen)
            g.drawPoints(points)
            record = (
                loc,
                name,
                g.width,
                g.lsb,
                g.height,
                g.tsb,
                pen.value,
                points.value,
            )
            digest.update((repr(record) + "\n").encode())
            count += 1
    return {"glyph_instances": count, "sha256": digest.hexdigest()}


def measure(font):
    from fontTools.pens.recordingPen import RecordingPen

    coverage = font["VARC"].table.Coverage.glyphs
    name, other = coverage[0], coverage[-1]

    def first():
        return font.getGlyphSet()[name].width

    def last():
        return font.getGlyphSet()[other].width

    def pair():
        gs = font.getGlyphSet()
        return gs[name].width, gs[other].width

    def widths():
        gs = font.getGlyphSet()
        return [gs[n].width for n in gs]

    def draw():
        gs = font.getGlyphSet()
        for n in gs:
            gs[n].draw(RecordingPen())

    # Include the construction cost in every pass. Discard initial decompilation.
    first()
    last()
    pair()
    widths()
    draw()
    result = {}
    for label, func, repeat in (
        ("first", first, 100),
        ("last", last, 100),
        ("pair", pair, 100),
        ("widths", widths, 10),
        ("draw", draw, 2),
    ):
        gc.collect()
        start = perf_counter_ns()
        for _ in range(repeat):
            func()
        result[label] = (perf_counter_ns() - start) / repeat
    return result


def worker(root, archive, mode):
    src = (root / "Lib").resolve()
    sys.path.insert(0, str(src))
    import fontTools
    from fontTools.ttLib import TTFont

    assert Path(fontTools.__file__).resolve().is_relative_to(src)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    values = {}
    with ZipFile(archive) as z:
        for member in FONTS:
            with TTFont(BytesIO(z.read(member))) as font:
                values[member] = check(font) if mode == "check" else measure(font)
    if mode == "check":
        for member in FIXTURES:
            with TTFont(root / "Tests" / member, lazy=True) as font:
                values[member] = check(font)
    print(json.dumps(values))


def run(root, archive, mode):
    cmd = [sys.executable, "-I", "-B", __file__, "--worker", root, archive, mode]
    return json.loads(subprocess.check_output(cmd))


def revision(root):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], text=True).strip()

    if git("status", "--porcelain", "--", "Lib", "Tests"):
        raise SystemExit(f"Dirty source tree: {root}")
    return git("rev-parse", "HEAD")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in VARIANTS:
        parser.add_argument(label, type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cycles", type=int, default=1)
    args = parser.parse_args()
    if args.cycles < 1:
        parser.error("--cycles must be positive")
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        parser.error("Expected NotoCJKVarCo_Fonts.zip from release v0.005")

    trees = {label: getattr(args, label) for label in VARIANTS}
    results = {
        "python": platform.python_implementation() + " " + platform.python_version(),
        "platform": [platform.system(), platform.release(), platform.machine()],
        "archive_sha256": ARCHIVE_SHA256,
        "commits": {key: revision(root) for key, root in trees.items()},
        "samples_ns_per_pass": [],
    }
    for label, tree in trees.items():
        print("Checking", label, flush=True)
        records = run(tree, args.archive, "check")
        if label == "base":
            results["checks"] = records
        elif records != results["checks"]:
            raise SystemExit(f"Output mismatch in {label}")
    print("All outputs match.", flush=True)

    # Each revision runs first, second and third equally often.
    for order in list(itertools.permutations(VARIANTS)) * args.cycles:
        print("Measuring", *order, flush=True)
        results["samples_ns_per_pass"].append(
            {key: run(trees[key], args.archive, "time") for key in order}
        )
    medians = results["median_ns_per_pass"] = {}
    for font in FONTS:
        medians[font] = {}
        for case in ("first", "last", "pair", "widths", "draw"):
            by_variant = medians[font][case] = {
                key: statistics.median(
                    row[key][font][case] for row in results["samples_ns_per_pass"]
                )
                for key in VARIANTS
            }
            print(font, case, "ms", *(round(x / 1e6, 4) for x in by_variant.values()))
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        main()
