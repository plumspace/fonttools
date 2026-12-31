"""Run from the experiment directory with two FontTools source checkouts."""

import gc
import hashlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter_ns
import tracemalloc
from urllib.parse import quote
from urllib.request import urlopen

COMMIT = "d50d12f162efc7bde4ce60f64b03949c56c9f317"
FONTS = {
    "SignWriting": (
        "notosanssignwriting/NotoSansSignWriting-Regular.ttf",
        "1da27fe7b8e959efaf338818f2a6c1aa2c02ff97cf60c34c6d0825675ebc53fb",
    ),
    "NotoSans": (
        "notosans/NotoSans[wdth,wght].ttf",
        "bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d",
    ),
    "Math": (
        "notosansmath/NotoSansMath-Regular.ttf",
        "3f495fe933c06786e4d5f6d86b8ee70b6753a68ee3b9d87528726de0f6e2c47d",
    ),
    "Symbols2": (
        "notosanssymbols2/NotoSansSymbols2-Regular.ttf",
        "7d5fb73b7ca67a6798101741f5d280a3d016a56a197afcd4199dbb57b4b82a21",
    ),
    "Amiri": (
        "amiri/Amiri-Regular.ttf",
        "ab391c4147d054c48976e98322ad0eefe1427aa0e0502a12a4c75d80a70cfcd7",
    ),
    "NotoSansKR": (
        "notosanskr/NotoSansKR[wght].ttf",
        "194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252",
    ),
    "Lato": (
        "lato/Lato-Regular.ttf",
        "d636e4683231f931eda222d588e944d082bfd3bdba02f928bee461c0f185b251",
    ),
}
CASES = {**dict.fromkeys(FONTS, 1), "tiny": 40, "standard": 40}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(root):
    root.mkdir(exist_ok=True)
    for name, (rel, expected) in FONTS.items():
        path = root / (name + ".ttf")
        if not path.exists():
            url = f"https://raw.githubusercontent.com/google/fonts/{COMMIT}/ofl/{quote(rel)}"
            with urlopen(url, timeout=90) as response:
                data = response.read()
            assert sha(data) == expected
            path.write_bytes(data)
        assert sha(path.read_bytes()) == expected


def worker(tree, root):
    sys.path.insert(0, str((tree / "Lib").resolve()))
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables import _p_o_s_t as post

    assert Path(post.__file__).resolve().is_relative_to(tree.resolve())
    inputs = {name: (root / (name + ".ttf")).read_bytes() for name in FONTS}
    inputs["tiny"] = (tree / "Tests/ttx/data/TestTTF.ttf").read_bytes()
    inputs["standard"] = (tree / "Tests/ttLib/data/Test-Regular.ttf").read_bytes()

    def edit(data):
        font = TTFont(io.BytesIO(data), recalcTimestamp=False)
        font.getGlyphOrder()
        font["post"].underlinePosition -= 1
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()

    for line in sys.stdin:
        name, action = line.split()
        data = inputs[name]
        count = CASES[name]
        gc.collect()
        if action == "details":
            font = TTFont(io.BytesIO(data))
            glyphs = len(font.getGlyphOrder())
            table = font["post"]
            saved = edit(data)
            readback = TTFont(io.BytesIO(saved))
            assert readback["post"].underlinePosition == table.underlinePosition - 1
            assert readback.getGlyphOrder() == font.getGlyphOrder()
            gc.collect()
            tracemalloc.start()
            edit(data)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            answer = dict(
                glyphs=glyphs,
                format=table.formatType,
                extras=len(getattr(table, "extraNames", [])),
                input_sha256=sha(data),
                output_sha256=sha(saved),
                peak_bytes=peak,
            )
        else:
            start = perf_counter_ns()
            for _ in range(count):
                saved = edit(data)
            elapsed = perf_counter_ns() - start
            answer = [elapsed / count / 1e6, sha(saved)]
        print(json.dumps(answer), flush=True)


def compare(before, after, root, pairs, output):
    processes = {}
    result = {"python": sys.version.split()[0], "pairs": pairs, "cases": {}}

    def request(side, name, command):
        p = processes[side]
        print(name, command, file=p.stdin, flush=True)
        return json.loads(p.stdout.readline())

    try:
        for side, tree in (("before", before), ("after", after)):
            processes[side] = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-X",
                    "utf8",
                    __file__,
                    "worker",
                    tree,
                    root,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
        for name, count in CASES.items():
            info = {side: request(side, name, "details") for side in processes}
            a, b = info.values()
            peaks = [a.pop("peak_bytes"), b.pop("peak_bytes")]
            assert a == b, (name, a, b)
            samples = {"before": [], "after": []}
            for i in range(-2, pairs):
                for side in (reversed(processes) if i % 2 else processes):
                    ms, digest = request(side, name, "time")
                    assert digest == a["output_sha256"]
                    if i >= 0:
                        samples[side].append(ms)
            stats = {}
            for side, values in samples.items():
                med = statistics.median(values)
                mad = statistics.median(abs(x - med) for x in values)
                stats[side] = {"median_ms": med, "mad_ms": mad}
            pct = 100 * (stats["after"]["median_ms"] / stats["before"]["median_ms"] - 1)
            print(name, stats, round(pct, 1), peaks, flush=True)
            result["cases"][name] = dict(
                a,
                batch=count,
                peak_before_after=peaks,
                summary=stats,
                change_pct=pct,
                samples_ms=samples,
            )
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    finally:
        for proc in processes.values():
            proc.stdin.close()
            proc.wait()


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        before, after, root, pairs, output = sys.argv[1:]
        fetch(Path(root))
        compare(Path(before), Path(after), Path(root), int(pairs), Path(output))
