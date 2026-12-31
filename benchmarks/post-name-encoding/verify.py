"""Cross-check name indices, aliases, duplicate extras and repeated serialization."""

import hashlib
from pathlib import Path
import random
import statistics
import subprocess
import sys
import timeit
from types import SimpleNamespace


def verify(tree):
    sys.path.insert(0, str((tree / "Lib").resolve()))
    from fontTools.ttLib.standardGlyphOrder import standardGlyphOrder as standard
    from fontTools.ttLib.tables import _p_o_s_t as post
    from fontTools.misc.testTools import FakeFont

    assert len(set(standard)) == len(standard) == 258
    assert post.packPStrings(["", b"\x00", "x" * 255]) == b"\0\x01\0\xff" + b"x" * 255
    for s, exc in [("x" * 256, ValueError), ("\u4e00", UnicodeEncodeError)]:
        try:
            post.packPStrings([s])
        except exc:
            pass
        else:
            raise AssertionError("unexpected acceptance")
    rng = random.Random(314)
    pool = standard + ["", "caf\xe9", "x" * 255, "same", "same", "unencoded.alt"]
    digest = hashlib.sha256()
    for i in range(1000):
        names = standard[:] if not i else rng.choices(pool, k=rng.randrange(1, 160))
        font = FakeFont(names)
        font["maxp"] = SimpleNamespace(numGlyphs=len(names))
        table = post.table__p_o_s_t()
        table.mapping = (
            {}
            if not i
            else {s: rng.choice(pool) for s in names if rng.randrange(8) == 0}
        )
        table.extraNames = ["same", "same"] + rng.choices(pool, k=rng.randrange(40))
        before = table.encode_format_2_0(font)
        assert table.encode_format_2_0(font) == before
        digest.update(before)
        digest.update(repr(table.extraNames).encode())
    print(digest.hexdigest())


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        verify(Path(sys.argv[2]))
    else:
        outputs = [
            subprocess.check_output(
                [sys.executable, "-I", "-B", __file__, "worker", path]
            )
            for path in sys.argv[1:3]
        ]
        assert outputs[0] == outputs[1]
        print("1000 cases match", outputs[0].decode().strip())
        sys.path.insert(0, str((Path(sys.argv[2]) / "Lib").resolve()))
        from fontTools.ttLib.tables import _p_o_s_t as post

        assert post._standardGlyphIndices == dict(
            zip(post.standardGlyphOrder, range(258))
        )
        print("Shallow dictionary bytes", sys.getsizeof(post._standardGlyphIndices))
        timings = timeit.repeat(
            "{name: i for i, name in enumerate(order)}",
            globals={"order": post.standardGlyphOrder},
            number=1000,
            repeat=11,
        )
        print(
            "Dictionary build, microseconds per iteration",
            [round(x * 1000, 3) for x in timings],
        )
        print("Median", statistics.median(timings) * 1000)
