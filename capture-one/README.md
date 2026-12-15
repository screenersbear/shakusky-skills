# Capture One: Notes for Mother

**Notes for Mother** notes the ratings, colour tags, picks and edits you make in Capture One, and hands them to
Mother's inbox in the format in `../docs/lesson-format.md`, app id `capture-one`.

**It runs on its own.** A small background helper (a launchd agent that `install.sh` puts in place) runs it every
5 minutes while Capture One is open. You never have to run it. It is still in Capture One's Scripts menu for a run
by hand.

## Running on its own

- Every minute launchd starts `auto-tick.sh`. If Capture One is not open (and no session was open a minute ago), it
  stops there, before any Python starts: nothing is read, nothing is written, no CPU to speak of.
- While Capture One is open, `capture_one_auto.py` runs the same read-only pass as the menu item once every interval
  (5 minutes to start). It skips a tick while Capture One is working hard (exporting or processing) or the last pass
  is still running, so you never wait on it.
- On the first tick after Capture One closes, it closes the session, and starts Cull Assist's report card in the
  background (when Cull Assist is installed): it grades Cull Assist's marks against your stars (see
  `../cull-assist/README.md`). For that, what a pass saw keeps each frame's file name. What the last pass read is already in
  Mother's inbox; changes made in the last minutes before quitting are read the next time Capture One is open, when
  they still show as changed (a shorter interval narrows that gap).
- No pop-ups and no focus stealing. macOS asks once, the first time it runs with Capture One open, whether
  "osascript" may control "Capture One"; after OK it never asks again.
- The switch and the interval: Mother > Settings > Learning, or

      python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" auto off
      python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" auto on 10

  Both write the same small file in Mother's connected folder (`capture-one/auto.json`). What the helper did last
  (`capture-one/helper.json`: when it last read, when the last note went) is what Mother shows as connected.

## What one pass does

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

Stars are read by Starky's rating guide, [rating-guide.md](rating-guide.md) (1 = a proof from his cull, 2 = behind the
scenes, 3 = knocked down or the raw a TIFF was made from, 4 = wild card, 5 = a final; red = a collaborator's pick,
yellow = his own), and the run's lesson says them that way. The marks Cull Assist sets (its 1 stars and its orange,
purple and blue) are Mother's own suggestions, not his choices, so they are not handed over as his.

    python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" kinds
    python3 "~/Library/Application Support/shakusky-skills/capture-one/capture_one_brain.py" switch edits off

## Install

    bash capture-one/install.sh          # install or update (the menu item and the helper)
    bash capture-one/install.sh remove   # take both out

## Tests

    python3 -m unittest discover -s capture-one/tests

The AppleScript compiles against Capture One 16's dictionary (`osacompile`). The Python side, the helper's ticks and
its switch are tested with made-up collections and a pretend Capture One; a session on a real catalog is the check
you do by hand (change a few stars and tags, and a note lands in Mother's inbox within one interval).
