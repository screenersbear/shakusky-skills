# Capture One: Notes for Mother

A Capture One AppleScript (Scripts menu, **Notes for Mother**) that notes the ratings, colour tags, picks and
edits you make, and hands them to Mother's inbox in the format in `../docs/lesson-format.md`, app id `capture-one`.

## What it does each time you run it

1. Reads the current collection: every frame's rating, colour tag and pick (one quick read each), and the
   adjustments and styles of the frames you have **selected** (up to 200), so a big catalog stays quick.
2. `capture_one_brain.py` compares that with what it saw last time and writes only what changed, as one new
   file in `connected/inbox/`. The first time it sees a collection it only takes note of where things stand.
3. It reads only. Nothing in Capture One is ever changed, and there are no pop-ups.

## What it records (each kind has a switch, all on to start)

| Kind | What is written |
| --- | --- |
| `ratings` | The star rating you give a frame, and the frame's file name. |
| `colors` | The colour tag you give a frame (1 red to 7 purple). |
| `picks` | Which variant of an image you pick. |
| `edits` | Exposure, contrast, brightness, saturation, highlight, shadow, white and black recovery, white balance (Kelvin and tint), clarity and structure, dehaze, vignetting, film grain, the film curve and ICC profile's names, and the styles applied. |

The adjustment names match the ones Mother reads from catalogs (Capture One edits), so both feed the same looks.

    python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" kinds
    python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" switch edits off

## Install

    bash capture-one/install.sh

## Tests

    python3 -m unittest discover -s capture-one/tests

The AppleScript compiles against Capture One 16's dictionary (`osacompile`). The Python side is tested with
made-up collections; a run on a real catalog is the next check.
