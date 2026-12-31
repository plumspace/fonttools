# Saving names in OpenType post format 2

Reading the glyph order and lowering the underline position by one font unit in Noto Sans SignWriting took **457 ms before and 131 ms after** on CPython 3.11.9, including opening and saving to memory. This font has 38,001 extra PostScript names. The same edit on Noto Sans with 4,280 extra names went from 39.6 ms to 31.6 ms. Format 3 stores no names and showed no consistent gain.

This is a follow-up to inspecting glyph access after [#4574](https://github.com/fonttools/fonttools/pull/4574). The workload was designed for this experiment. OpenAI Codex found the bottleneck, implemented the change and ran the checks. No user report is implied.

- [Baseline](https://github.com/fonttools/fonttools/commit/9d16e6f8b80128236203ac41b7e528cd135b2580) and [patch](https://github.com/plumspace/fonttools/commit/e34f10859da955569fb2c959851f08ed8401d4db) on separate worktrees.
- [Google Fonts inputs](https://github.com/google/fonts/tree/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl) pinned by commit and individual SHA-256 in [compare.py](compare.py). No font downloads occur in the timed code.
- [Baseline profile](baseline-profile.txt) of opening, reading the glyph order and saving without the edit. On SignWriting the growing bytes concatenations in `packPStrings` took 306 ms of self time and filtering extras took 36 ms. On Noto Sans the corresponding times were 5 ms and 4 ms. These are individual profiler samples, separate from the measurements below.
- The patch appends each length and encoded name to a bytearray and looks up standard names in a fixed reverse map. The measured effect includes both changes.

## Timings

Windows build 26300, AMD Ryzen 5 7600, 64-bit CPython. Each interpreter ran the baseline and patch in two long-lived processes taking turns. For each input we ran two warm-up pairs, then 20 pairs in alternating order. The clock covers a fresh `TTFont` over bytes, `getGlyphOrder()`, decrementing `post.underlinePosition`, `save()` and reading back the buffer. Imports, disk I/O, explicit GC before each sample, validation and memory profiling are outside the clock. Font timestamps are fixed with `recalcTimestamp=False`.

Entries are medians with median absolute deviations in parentheses. Change is the percentage difference between medians. The two small FontTools fixtures use 40 edits per sample and report time per edit. All other samples measure one edit.

### CPython 3.11.9

| Input | Glyphs | Extra names | Before, ms (MAD) | After, ms (MAD) | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| SignWriting | 38218 | 38001 | 456.915 (4.603) | 130.756 (2.778) | -71.4% |
| NotoSans | 4515 | 4280 | 39.584 (0.363) | 31.568 (0.385) | -20.2% |
| Math | 5130 | 4990 | 27.464 (0.611) | 17.281 (0.343) | -37.1% |
| Symbols2 | 2976 | 2755 | 22.921 (0.351) | 18.583 (0.457) | -18.9% |
| Amiri | 6710 | 0 | 9.010 (0.073) | 8.985 (0.157) | -0.3% |
| NotoSansKR | 24964 | 0 | 180.482 (1.548) | 181.395 (1.251) | +0.5% |
| Lato | 3023 | 0 | 11.549 (0.214) | 11.237 (0.280) | -2.7% |
| tiny | 6 | 2 | 0.465 (0.010) | 0.457 (0.006) | -1.7% |
| standard | 54 | 0 | 0.466 (0.006) | 0.423 (0.003) | -9.3% |

### CPython 3.14.6

| Input | Glyphs | Extra names | Before, ms (MAD) | After, ms (MAD) | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| SignWriting | 38218 | 38001 | 499.122 (7.316) | 156.994 (1.776) | -68.5% |
| NotoSans | 4515 | 4280 | 46.937 (0.585) | 38.436 (0.318) | -18.1% |
| Math | 5130 | 4990 | 32.153 (0.289) | 20.661 (0.206) | -35.7% |
| Symbols2 | 2976 | 2755 | 27.296 (0.143) | 22.850 (0.230) | -16.3% |
| Amiri | 6710 | 0 | 10.335 (0.150) | 10.365 (0.207) | +0.3% |
| NotoSansKR | 24964 | 0 | 227.099 (8.362) | 231.053 (6.767) | +1.7% |
| Lato | 3023 | 0 | 13.616 (0.208) | 13.625 (0.257) | +0.1% |
| tiny | 6 | 2 | 0.501 (0.007) | 0.503 (0.006) | +0.5% |
| standard | 54 | 0 | 0.510 (0.005) | 0.479 (0.009) | -6.1% |

The first four fonts and the last two fixtures use format 2. Amiri, Noto Sans KR and Lato are format 3 controls. Noto Sans KR took 1.7% longer on 3.14.6, within the observed variation. The six-glyph fixture also varied in direction. These figures describe a local, warm, in-memory metadata edit. A workflow copying an untouched table can skip encoding entirely. This experiment does not measure rendering, full subsetting or disk throughput.

[3.11 raw pairs](python311.json) and [3.14 raw pairs](python314.json) include hashes, input details and one separate `tracemalloc` peak per build and input. SignWriting peaked around 25.8 MB on both sides on 3.11. This is a Python allocation measurement, excluding imports. The reverse dictionary occupies 6,576 shallow bytes and its construction took a median of 6.48 µs on 3.11 and 8.17 µs on 3.14 in isolation, across 11 batches of 1,000. See [3.11 checks](verify311.txt) and [3.14 checks](verify314.txt).

## Reproduction

Use a clean Python environment. The timing and differential scripts use the standard library and the two FontTools source trees. Run these commands from a new directory with Git and Python on PATH. Repeat the Python commands with the second interpreter and a different output file.

```sh
git init sources
git -C sources fetch --depth=2 https://github.com/plumspace/fonttools.git e34f10859da955569fb2c959851f08ed8401d4db
git -C sources worktree add --detach ../before 9d16e6f8b80128236203ac41b7e528cd135b2580
git -C sources worktree add --detach ../after e34f10859da955569fb2c959851f08ed8401d4db
git -C sources fetch --depth=1 https://github.com/plumspace/fonttools.git bench-post-name-encoding
git -C sources checkout --detach FETCH_HEAD
python -I -B sources/benchmarks/post-name-encoding/compare.py before after fonts 20 result.json
python -I -B sources/benchmarks/post-name-encoding/verify.py before after
python -I -B sources/benchmarks/post-name-encoding/profile_save.py before fonts
```

The raw inputs for `tiny` and `standard` are `Tests/ttx/data/TestTTF.ttf` and `Tests/ttLib/data/Test-Regular.ttf`. The benchmark verifies identical saved SHA-256 digests across builds for each input, including the last output of every timed batch. It also reopens one output per input and build and checks glyph order and underline position. [verify.py](verify.py) compares a digest covering 1,000 deterministic cases per build, including aliases, repeated serialization and duplicate extra names. It checks empty, 255-byte, overlong and non-Latin-1 strings separately. An overlong name still raises `ValueError` but CPython's message now uses “byte” in place of “bytes”.

## Tests

CPython 3.11.9 with pytest 9.2.0, lxml 6.1.3, brotli 1.2.1, zopfli 0.4.0, uharfbuzz 0.52.0, unicodedata2 18.0.0 and skia-pathops 0.9.0. In each checkout put its `Lib` directory first on PYTHONPATH and run the following command.

```sh
python -m pytest -q -o addopts="" Tests/ttLib Tests/ttx Tests/subset -rs
```

Baseline 2,809 passed and patch 2,811 passed. Each had 83 passing subtests, a pre-existing collection warning for TestVisitor and one skip when lxml was present. The skipped missing-lxml test passed separately on the patch without lxml. The six post tests also passed on CPython 3.14.6.
