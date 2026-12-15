# Cull Assist

Marks shots in a Capture One session so culling goes faster, by Starky's rating guide
([../capture-one/rating-guide.md](../capture-one/rating-guide.md)). **It only reads your photos: it never moves,
renames or deletes them.** In Capture One it sets nothing but 1 stars and three colour tags you don't use.

- **1 star**: usable, the same as your own first cull. Only on a shot with no stars yet: a star you set is never
  changed, and it never sets 2 to 5.
- **Orange = maybe**: borderline focus, or a main face that's too dark or too bright.
- **Purple = misfire**: missed focus on a well-lit face, a flash misfire (near-black, or much darker than the flash
  shots around it), blown out, or closed eyes on the main face or a co-subject (any other face at least 80% of the
  main face's size, like the other half of a couple).
- **Blue = near-duplicate**: a shot in a burst that isn't the one it would keep. The one it would keep (not a
  reject, eyes open, the sharpest) gets the star; which frame the moment lands in stays your call.
- **Never red or yellow**: those are your 5s (red = a collaborator's pick, yellow = your own). A red or yellow tag is
  never set, changed or cleared, even one an older Cull Assist set.
- **No keywords.** Keywords an older Cull Assist added under "Cull Assist" are taken off the shots; yours never.

## Using it in Capture One

Scripts menu:

- **Cull Assist – Sample**: checks 100 shots (10 runs of back-to-back shots spread over the session) and
  opens the contact sheet. Use it to tune the settings. It sets no marks.
- **Cull Assist**: checks the selected shots, or every shot in the open collection when one or none are
  selected. A short "Cull Assist is running" popup shows when it starts and closes by itself. It runs in the background, so you
  can keep working. When it's done it sets the marks and shows a popup with the counts
  and an Open Contact Sheet button. If something goes wrong, the popup says so and opens the log.

Colour tags you set yourself are never overwritten. Running it again updates or clears only the colours Cull
Assist set before; stars it set are kept (`~/Library/Application Support/Cull Assist/star_state.json` lists them, so
Mother and Notes for Mother can tell its stars from yours).

## Settings

`~/Pictures/Cull Assist/settings.toml`. Each number is explained in the file. Change one, save, and run the
Sample again. Re-runs reuse the stored measurements, so they take seconds (only `[faces]` changes measure
again). The contact sheet shows every shot's numbers, and charts of where your lines fall.

## Reports

Each check makes a folder in `~/Pictures/Cull Assist/Reports` with:

- `report.csv`: one row per shot, with every score, the verdict, the reason, its mark and why.
- `contact_sheet.html`: thumbnails grouped by verdict, with each shot's mark. Tick "Show measured
  faces" to see which face and eyes were judged.
- `Apply marks.applescript`: the script that sets the marks. You can run it again from Script Editor.

The log is in `~/Library/Logs/Cull Assist.log`.

## How it judges

1. ExifTool pulls each RAW's embedded full-size preview JPEG (the RAW itself is never decoded). It's
   decoded at half size and turned upright.
2. **Faces**: OpenCV's YuNet finds faces, even small ones. Each of the six biggest faces gets:
   - eye sharpness: variance of the Laplacian over the sharper eye, so shallow depth of field isn't held
     against the shot;
   - its brightness;
   - its eye aspect ratio, from MediaPipe's face landmarks.
3. **Focus** is judged on the main face: whichever face big enough to judge has the sharpest eyes. At a
   party the biggest face is often a guest in the foreground. Dim faces count up to 6× sharper, because
   sharpness measures lower in low light. A dark face or nearly closed eyes is never rejected for focus,
   only sent to REVIEW; closed eyes aren't judged for focus at all. Shots without a usable face use
   centre-weighted sharpness and are never rejected for focus.
4. **Closed eyes** are checked on the main face and its co-subjects (other faces at least 80% of its size).
5. **Exposure**: % clipped black and white and the average brightness, for the whole shot and the main face.
6. **Misfires**: each shot is compared with the nearest flash shot before and after it at the same ISO,
   shutter speed and aperture, within 10 seconds. 2.5 stops darker is a misfire whatever the camera
   recorded; 0.5 stops is enough when the camera also recorded that the flash didn't fire (with a slow
   shutter the room light still shows, so a misfire is only a little darker).
7. **Bursts**: shots within 2 seconds of each other that look alike (perceptual hash).

The defaults were tuned on Lindsey's 50th (1,552 shots, Nov 2026).

## Command line

```bash
"$HOME/Library/Application Support/Cull Assist/venv/bin/python" "$HOME/Library/Application Support/Cull Assist/app/cull_assist.py" "/path/to/Capture" --sample
```

Leave out `--sample` to check every shot. Add `--apply-tags` to mark the open Capture One collection.

## Changing the code

The code lives in this folder. Capture One runs the copy in `~/Library/Application Support/Cull Assist`,
so run `./install.sh` after any change. It also sets everything up on a new Mac: ExifTool, a private
Python 3.12, the face models and the two Scripts menu items. It needs no admin password. To run the tests:

```bash
"$HOME/Library/Application Support/Cull Assist/venv/bin/python" -m pytest -p no:cacheprovider tests
```

To remove Cull Assist, delete `~/Library/Application Support/Cull Assist`, `~/Library/Caches/Cull Assist`,
the two scripts in `~/Library/Scripts/Capture One Scripts` and, if you like, `~/Pictures/Cull Assist`.

## Report card: does it get better?

Yes. After you rate a session your own way, the report card compares every frame Cull Assist marked with your stars
and colour tags now, and tunes the settings toward your stars on its own:

- her **1 stars**: kept as a proof, raised to 2 to 5, or taken back to none;
- her **orange, purple and blue**: left unrated (she was right) or used anyway (you overruled her), and which of
  them became finals (5 stars, or red or yellow).

A session counts as rated once you have clearly rated it yourself (a 2 to 5, a red or yellow tag, or one of her marks
undone). Until then it waits. Re-runs of the same session use the newest report; samples are skipped.

It runs on its own each time Capture One closes (Notes for Mother starts it in the background), or by hand:

```bash
"$HOME/Library/Application Support/Cull Assist/venv/bin/python" "$HOME/Library/Application Support/Cull Assist/app/report_card.py"
```

What it makes:

- **For Mother**, in her inbox as app `cull-report-card`: lessons on how often you agreed with each mark and each
  reason ("When Cull Assist marks a frame for missed focus, you still use it 4 of 5 times"), one line per frame you
  overruled (file name, her mark, its reason, your stars), and which settings line your stars suggest changing. Each
  kind has a switch (`report_card.py kinds`, `report_card.py switch overrules off`). A session is sent again only when
  your stars on it change, and then only the frames that changed.
- **For retuning**, `~/Pictures/Cull Assist/Report card.md`: agreement by mark and by reason, how her burst picks held
  up, and for each settings line the measured numbers of the frames you used and left, with a suggested number when at
  least 3 frames back one. It has no file or session names, so you can hand it to Claude to rebuild the thresholds.
  Suggestions are first guesses: try them on a Sample before keeping them.
- `report-card.csv` beside each report: every frame, her mark, your stars and the outcome (with file names; stays on
  your Mac).

**Tuning itself.** After each newly rated session, it may move a settings line one small step (10 or 20%) toward
your stars, in `~/Pictures/Cull Assist/settings.toml`. Only the lines the review tests, only when at least 5 frames back
the change and they outnumber the frames it would get wrong 3 to 1, and only once per new session, so it never keeps
nudging on the same shoots. Every change keeps a copy of the file before it (`settings history/`), adds a line to
`Tuning log.md` (both beside `settings.toml`), and tells Mother. The next Cull Assist run uses the new numbers.

    report_card.py undo        put the settings back as they were before its last change
    report_card.py auto off    stop it tuning; it only suggests (auto on to start again)

Your stars come from what Notes for Mother last saw in Capture One, so it needs Notes for Mother installed and a pass
over the collections you rated (it reads every collection it has seen, Capture folder and Selects alike).

## Mother

Mother (shakusky's brain) reads the reports in `~/Pictures/Cull Assist/Reports` (each shot's mark and why), and at
night runs Cull Assist on the session open in Capture One when the Mac is idle (her Cull overnight job). Cull
Assist itself never waits on Mother and sends nothing anywhere.

Your own thresholds live in `~/Pictures/Cull Assist/settings.toml`, made once from `cullassist/default_settings.toml`
(the example with every setting explained). That file stays on your Mac and is never committed.
