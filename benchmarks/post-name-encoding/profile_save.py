from pathlib import Path
import io, cProfile, pstats, sys, time

sys.path.insert(0, str(Path(sys.argv[1], "Lib").resolve()))
from fontTools.ttLib import TTFont


def roundtrip(data):
    font = TTFont(io.BytesIO(data), recalcTimestamp=False)
    font.getGlyphOrder()
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


for p in sorted(Path(sys.argv[2]).glob("*.ttf")):
    data = p.read_bytes()
    f = TTFont(io.BytesIO(data))
    order = f.getGlyphOrder()
    post = f["post"]
    print(p.name, len(order), post.formatType, len(getattr(post, "extraNames", [])))
    for _ in range(3):
        t = time.perf_counter()
        saved = roundtrip(data)
        print(round(1000 * (time.perf_counter() - t), 2), len(saved))
    profile = cProfile.Profile()
    profile.runcall(roundtrip, data)
    pstats.Stats(profile).strip_dirs().sort_stats("time").print_stats(6)
