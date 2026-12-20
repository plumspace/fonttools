# Measuring VARC glyph access in FontTools

These [raw samples for CPython 3.14](results-314.json) and [CPython 3.11](results-311.json) compare the same four [Noto CJK VarCo test fonts](https://github.com/notofonts/noto-cjk-varco/releases/tag/v0.005). Each pass either reads every advance width or draws each glyph to a new `RecordingPen`. The pen accepts variable components directly. The timings cover Python glyph access and pen calls and exclude rasterization, layout and display.

The first prototype indexed coverage immediately. It made a single lookup several times more expensive. The submitted change saves the position of the first glyph if covered and indexes coverage on the next request. A small batch can still cost more than the original linear scan. A long pass amortizes that cost. The index reuses the existing mapping, retaining an integer per covered glyph. Recreate the glyph set after editing VARC coverage in place.

Profiling a full pass through the Sans SC TTF on the base revision showed 2,700 calls to `applyTransformDeltas` and 2,700 top-level calls to `deepcopy`. Only the transform changes. A shallow component copy with a private transform avoids copying the axis data recursively.

## Measurements

The first table for each interpreter shows milliseconds per complete pass. The second shows the cost of creating a glyph set and reading the width of the first covered glyph, the last covered glyph, or both in sequence. Each arrow goes from base to submitted, in microseconds.

### CPython 3.14.6

| Font | Pass | Base (ms) | Index prototype (ms) | Submitted (ms) | Base / submitted |
| --- | --- | ---: | ---: | ---: | ---: |
| Sans SC · TTF | Widths | 4.682 | 0.412 | 0.435 | 10.78× |
| Sans SC · TTF | Draw | 95.66 | 86.42 | 70.53 | 1.36× |
| Sans SC · CFF2 | Widths | 4.732 | 0.404 | 0.427 | 11.08× |
| Sans SC · CFF2 | Draw | 106.92 | 103.41 | 84.19 | 1.27× |
| Serif JP · TTF | Widths | 4.722 | 0.415 | 0.430 | 10.97× |
| Serif JP · TTF | Draw | 111.76 | 102.79 | 81.89 | 1.36× |
| Serif JP · CFF2 | Widths | 4.704 | 0.406 | 0.432 | 10.89× |
| Serif JP · CFF2 | Draw | 131.71 | 122.36 | 97.93 | 1.34× |

| Font | First (µs) | Last (µs) | Both (µs) |
| --- | ---: | ---: | ---: |
| Sans SC · TTF | 29.8 → 32.4 | 37.6 → 36.7 | 36.8 → 113.2 |
| Sans SC · CFF2 | 29.6 → 30.0 | 37.8 → 39.8 | 37.3 → 112.0 |
| Serif JP · TTF | 30.4 → 30.2 | 36.6 → 37.4 | 37.7 → 110.7 |
| Serif JP · CFF2 | 29.9 → 30.6 | 37.6 → 37.7 | 37.6 → 110.8 |


### CPython 3.11.9

| Font | Pass | Base (ms) | Index prototype (ms) | Submitted (ms) | Base / submitted |
| --- | --- | ---: | ---: | ---: | ---: |
| Sans SC · TTF | Widths | 4.099 | 0.396 | 0.465 | 8.81× |
| Sans SC · TTF | Draw | 111.72 | 102.79 | 80.38 | 1.39× |
| Sans SC · CFF2 | Widths | 4.167 | 0.363 | 0.370 | 11.26× |
| Sans SC · CFF2 | Draw | 134.05 | 116.30 | 97.67 | 1.37× |
| Serif JP · TTF | Widths | 4.443 | 0.364 | 0.375 | 11.86× |
| Serif JP · TTF | Draw | 129.57 | 120.06 | 88.39 | 1.47× |
| Serif JP · CFF2 | Widths | 4.344 | 0.351 | 0.364 | 11.93× |
| Serif JP · CFF2 | Draw | 147.67 | 138.71 | 109.22 | 1.35× |

| Font | First (µs) | Last (µs) | Both (µs) |
| --- | ---: | ---: | ---: |
| Sans SC · TTF | 29.7 → 30.1 | 35.3 → 41.2 | 35.4 → 110.8 |
| Sans SC · CFF2 | 29.8 → 30.5 | 35.3 → 37.8 | 36.6 → 102.6 |
| Serif JP · TTF | 29.4 → 30.0 | 36.5 → 39.0 | 36.9 → 97.8 |
| Serif JP · CFF2 | 29.5 → 31.4 | 36.7 → 38.8 | 36.7 → 102.8 |


## Reproduce the measurements

Use Git and CPython 3.11 or newer. The script imports FontTools from three local checkouts. It needs no extra Python packages. Download [Noto CJK VarCo v0.005](https://github.com/notofonts/noto-cjk-varco/releases/tag/v0.005) as the original ZIP. The script checks its SHA-256 before reading the four VARC test fonts in memory.

```sh
git clone --single-branch --branch codex/varc-benchmark https://github.com/plumspace/fonttools.git varc-lab
cd varc-lab
git worktree add --detach ../varc-base 1e57758f2a586a0457dfaaedabd3a9cd9fec66be
git worktree add --detach ../varc-index e1543a4946f62edfc689fa3f8ce0bb23dd76c76a
git worktree add --detach ../varc-both 54a2b879871ce7dec05ec49d192d147f18254841
curl -fLO https://github.com/notofonts/noto-cjk-varco/releases/download/v0.005/NotoCJKVarCo_Fonts.zip
python Benchmarks/varc/compare.py ../varc-base ../varc-index ../varc-both NotoCJKVarCo_Fonts.zip local-results.json
```

The three revisions are the upstream base, a prototype indexing coverage on the first lookup, and the submitted change. The last revision defers the index to the second lookup and gives each variable component its own shallow copy of the transform before applying deltas.

## What the timings cover

- The four public test fonts contain 1,128 glyphs for Sans SC (1,107 covered by VARC) and 1,133 for Serif JP (1,115 covered), each in TrueType and CFF2 form.
- Each sample runs in a new Python process with an already loaded font. A warm-up of each operation precedes the timings. File I/O, import and initial table decompilation fall outside the timer. Every timed pass constructs a fresh glyph set at the default location, so index construction is included.
- All six orders of the three revisions run once per cycle. Each cell reports the median of six per-process averages measured with `perf_counter_ns`. Each average covers 100 single or paired lookups, 10 width passes or 2 drawing passes. Use `--cycles 2` to repeat all six orders.
- Results depend on the machine and fonts. These samples came from one AMD Ryzen 5 7600 running 64-bit Windows. The JSON files include all samples in nanoseconds per pass, the exact Git revisions and the Python version.

## Output comparison

Before timing, the script checks the four Noto fonts and five small FontTools fixtures, including Hangul, conditional components and static VARC examples. For each variable font it visits the default location, normalized `wght` 0.5, normalized `wght` 1.0 and the default again on the same font. Static fonts use the default only.

For each revision and Python version the check covers 18,211 glyph instances. It verifies glyph order and compares per-font SHA-256 digests of the Python representations of glyph names, locations, horizontal and vertical metrics, `draw` recordings and `drawPoints` recordings. All three revisions matched within each interpreter. These checks exercise the selected fonts and locations only.
