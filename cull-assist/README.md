# Cull Assist

Flags shots in a Capture One session so culling goes faster. **It only reads your photos: it never moves,
renames or deletes them.** In Capture One it changes nothing but colour tags and its own keywords.

- **Red = REJECT**: clear technical failures only. Flash misfires (near-black, or much darker than the
  flash shots around it), blown-out shots, and missed focus on a well-lit face.
- **Yellow = REVIEW**: borderline focus, or a main face that's too dark or too bright.
- **Green**: the only KEEP in its burst (every other shot in the burst is flagged).
- Everything else is KEEP and gets no tag.

Keywords, all under **Cull Assist**:

- **Cull Assist > Eyes closed**: the main face (the one focus is judged on) or a co-subject has its eyes
  closed. A co-subject is any other face at least 80% of the main face's size, like the other half of a
  couple. This never changes the colour tag.
- **Cull Assist > Burst NN**: every shot in a run of near-duplicates, numbered in time order, so you can
  pick between the usable ones yourself.

## Using it in Capture One

Scripts menu:

- **Cull Assist – Sample**: checks 100 shots (10 runs of back-to-back shots spread over the session) and
  opens the contact sheet. Use it to tune the settings. It sets no tags.
- **Cull Assist**: checks the selected shots, or every shot in the open collection when one or none are
  selected. A short "Cull Assist is running" popup shows when it starts and closes by itself. It runs in the background, so you
  can keep working. When it's done it sets the colour tags and keywords and shows a popup with the counts
  and an Open Contact Sheet button. If something goes wrong, the popup says so and opens the log.

Colour tags you set yourself are never overwritten. Running it again updates or clears only the tags Cull
Assist set before, and adds or removes only keywords under Cull Assist. Capture One doesn't let scripts
delete keywords from the session's keyword list, so a Burst number no shot uses any more can stay listed
there; it's on no shot.

## Settings

`~/Pictures/Cull Assist/settings.toml`. Each number is explained in the file. Change one, save, and run the
Sample again. Re-runs reuse the stored measurements, so they take seconds (only `[faces]` changes measure
again). The contact sheet shows every shot's numbers, and charts of where your lines fall.

## Reports

Each check makes a folder in `~/Pictures/Cull Assist/Reports` with:

- `report.csv`: one row per shot, with every score, the verdict and the reason.
- `contact_sheet.html`: thumbnails grouped by verdict, with each shot's keywords. Tick "Show measured
  faces" to see which face and eyes were judged.
- `Apply colour tags.applescript`: the script that sets the tags and keywords. You can run it again from
  Script Editor.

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

Leave out `--sample` to check every shot. Add `--apply-tags` to tag the open Capture One collection.

## Changing the code

The code lives in this folder. Capture One runs the copy in `~/Library/Application Support/Cull Assist`,
so run `./install.sh` after any change. It also sets everything up on a new Mac: ExifTool, a private
Python 3.12, the face models and the two Scripts menu items. It needs no admin password. To run the tests:

```bash
"$HOME/Library/Application Support/Cull Assist/venv/bin/python" -m pytest -p no:cacheprovider tests
```

To remove Cull Assist, delete `~/Library/Application Support/Cull Assist`, `~/Library/Caches/Cull Assist`,
the two scripts in `~/Library/Scripts/Capture One Scripts` and, if you like, `~/Pictures/Cull Assist`.

## Mother

Mother (shakusky's brain) reads the reports in `~/Pictures/Cull Assist/Reports` to learn which shots get kept. Cull
Assist itself never waits on Mother and sends nothing anywhere.

Your own thresholds live in `~/Pictures/Cull Assist/settings.toml`, made once from `cullassist/default_settings.toml`
(the example with every setting explained). That file stays on your Mac and is never committed.
