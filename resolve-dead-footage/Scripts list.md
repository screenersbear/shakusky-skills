# Resolve scripts

The DaVinci Resolve scripts we've built, for the free version (Studio works too). All of them run from **Workspace → Scripts** in Resolve, never change your original timeline, and never delete anything.

| Script | What it does | Mac | Windows |
|---|---|---|---|
| Cut Bad Footage from Timeline | Splits a timeline into "Bad Cuts - Good" and "Bad Cuts - Removed (Review)" timelines, with unusable footage removed | Yes | Yes |
| Make Vertical Timeline | Makes a vertical (9:16) copy of a timeline, with every clip reframed to follow the subject | Yes | No |
| Make Highlight Reel | Cuts a timeline down to a reel of 15 seconds to 5 minutes, with the shot length you pick, balanced across the shoot's scenes, without repeats | Yes | No |
| Cut Dead Air from Timeline | Cuts silences (and optionally "um"s, by sound, no transcription) into "Dead Air - Tightened" plus "Dead Air - Removed (Review)" timelines | Yes | No |

## Cut Bad Footage from Timeline

- **Makes:** "<timeline> - Bad Cuts - Good" (usable parts in order, red marker at each cut) and "<timeline> - Bad Cuts - Removed (Review)" (everything removed, each piece marked with why).
- **Asks:** one tick box, "Expect long clips" (Windows: a Yes / No question). Your last answer is offered first next time.
- **Cuts:** lens cap / black, blurry or out of focus, shaky camera moves and fumbles, blown out (mostly white) frames, camera left rolling, damaged frames (Mac only), accidental clips under 1.5 seconds.
- **Protect with green:** a clip coloured green on the timeline is never cut. A green marker on a moment (timeline ruler, on the clip, or on the clip in the media pool) keeps whatever would have been cut around it (the whole bad stretch it sits in). The summary says how much green saved, e.g. "Kept 25.9s you marked green that would have been cut (5 pieces)". Same green as Make Highlight Reel's must-haves. Mac and Windows.
- **Long still shots:** a still shot of nothing (floor, wall, inside a bag) is always cut. Other shots holding still for 2+ minutes are kept if someone is in shot or talking (interviews, tripod portraits; Mac only, found with Apple's Vision and the clip's sound). With "Expect long clips" ticked, nothing else is cut just for holding still (scenery, products). The summary lists the long still shots it kept and why.
- **Checks:** clips on track V1 only.
- **Tune it:** `settings.txt` in `~/Library/Application Support/Dead Footage Tools` (Windows: `%APPDATA%\Dead Footage Tools`).
- **Log of the last run:** `last-run.log` in the same folder.

## Make Vertical Timeline

- **Makes:** "<timeline> - Vertical", the same clips on the same tracks with width/height swapped (1920×1080 → 1080×1920).
- **Reframes:** every horizontal video clip is set to Scaling: Fill and follows the person with **Position keyframes**, the red-diamond keyframes in Inspector → Transform → Position (faces turned to camera win; with nobody in shot it aims at what stands out most). No Fusion.
- **Adjust a clip:** move, add or delete its Position keyframes in the Inspector or the keyframe editor; Zoom under 1 shows more of the shot.
- **How:** Resolve's scripting can't create Inspector keyframes, so it exports the timeline as FCPXML, the helper adds Fill and the keyframes, and Resolve imports it back. Afterwards it copies over each clip's grade (CopyGrades; checked in Resolve on a reel with Primary + HDR corrections), clip colours, markers, disabled clips and track names. A **timeline grade** can't be copied by a script (a new timeline has no timeline nodes, scripts can't add nodes, and saving stills as grade files fails from scripts), so the summary names it and says how to paste it over: Color page → original → node editor on Timeline → copy the node(s) → vertical copy → Timeline → paste. Fusion effects, titles and other Resolve-only effects don't survive FCPXML; the summary lists what's missing. Importing a vertical FCPXML also switches the project's resolution to vertical (and every timeline that follows the project settings), so the script notes all project settings first and puts them back.
- **Leaves alone:** photos, clips that are already vertical.
- **Checked in Resolve 10-23:** keyframes show as red diamonds (you confirmed), the framing follows, every clip lands at the same place and length (trimmed clips too), and colours and markers come across.
- **Leaves alone:** photos, clips that already have a Fusion effect, clips that are already vertical.
- **Export:** 1080×1920 for the sharpest result.
- **Log of the last run:** `vertical-last-run.log`.

## Make Highlight Reel

- **Asks:** reel length (15 s, 30 s, 45 s, 1, 1.5, 2, 3, 4 or 5 minutes) and shot length (Automatic, or 1, 1.5, 2, 2.5, 3, 4 or 5 seconds), in one pop-up with two menus (plus OK / Mark green first / Cancel). Your last choices are offered first next time.
- **Makes:** "<timeline> - Highlight 2m" (plus "(1s shots)" etc. when you pick a shot length) from the clips on V1, in shoot order, each shot's clip coloured by its scene (no markers). Scene colours in order: blue, orange, purple, yellow, teal, pink, tan, navy, apricot, violet, brown, beige, then round again; the summary says which colour is which scene. Never green, which means "must-have".
- **Also makes:** "<reel> - Left Out", with everything the reel didn't use: the rest of every clip, in shoot order, coloured by scene the same way (bits under half a second between two reel shots are skipped). The reel stays the open timeline. Automatic shot length: 1.5 s for 15 s reels, 2 s up to 45 s, 2.5 s up to 2 min, 3 s beyond.
- **Exact length:** the reel is always exactly the length picked (checked for all 72 combinations). Every shot gets an equal share, so when the reel doesn't divide evenly by the shot length, shots are up to a quarter second off (e.g. 45 s of 2 s shots = 23 shots of about 1.96 s).
- **Must-haves:** mark them **green** before running it. The pop-up reminds you, says how many green marks it found, and has a "Mark green first" button that stops and shows how. Whole clip: right-click it on the timeline → Clip Color → Green. One moment: playhead on it, press M, double-click the marker → color Green. A green marker on a moment (timeline ruler, on the clip, or on the clip in the media pool) puts that moment in, centred on the marker; a clip coloured green puts in that clip's best moment. Marked shots always go in (even over dead footage), count toward their scene's share; `highlight-last-run.log` lists them. Other colours are ignored.
- **Long reels:** if a shoot runs out of distinct moments, it fills up with similar-looking (then weaker) moments and the summary says how many; if there still isn't enough usable footage, the reel comes out shorter and says so.
- **Scenes:** found from pauses between recordings (15+ minutes, or 3+ minutes with a change of place/look) and how alike clips look. Time is shared equally between scenes; a scene without enough good, different-looking moments hands its share to the others.
- **Picks:** sharp, steady moments with someone in shot and a bit of action; skips dead footage (same checks as Cut Bad Footage) and near-identical shots.
- **Shot sizes:** mixes close-ups, medium shots and wides. Size comes from how big the face is in frame (close-up: face a quarter of the frame height or more; wide: under about an eighth, or someone seen head to toe; medium in between). Within each scene it takes the sizes in turn, as long as the best moment of that size scores nearly as well as the best overall, so quality doesn't drop. Shots with nobody in them aren't sought out (they're mostly empty set between takes). The summary lists the mix, e.g. "Shot sizes: 7 close-ups, 8 medium, 8 wide". On a 42-minute shoot, a 1-minute reel went from 11 close-ups / 6 medium / 7 wide to 7 / 8 / 9, and a 2-minute one from 17 / 20 / 10 to 15 / 16 / 16, at the same average quality.
- **Works on:** raw timelines or a "- Bad Cuts - Good" timeline from Cut Bad Footage. Run Make Vertical Timeline on the reel for a vertical version.
- **Tune it:** the `scene_*`, `duplicate_similarity` and `size_*` lines in `settings.txt` (`size_variety_leeway` 0 turns the size mixing off; higher mixes more).
- **Log of the last run:** `highlight-last-run.log`.
- **No limit (trim)** (last reel-length choice; BUILT 11-04, NOT INSTALLED or tested on real footage yet): makes "<timeline> - Highlight Trim", all the usable footage except repeats, in shoot order, each piece at its own length (shot length doesn't apply). Dead footage goes (Cut Bad Footage's checks); each clip's usable footage splits into moments where the picture changes; a moment that looks like a better one already kept, at the same shot size, is a repeat and goes; a picture holding over 6 s keeps its best 6 s; stretches with someone talking stay whole (no transcription, so repeated lines can't be told apart). A green clip stays whole; a green marker keeps the moment it's in (or the dead stretch it touches). Kept pieces that meet join up. Left Out timeline as usual. Summary: length vs the timeline's, then what was taken out (dead footage, repeats, held pictures) and talking kept. Tune with `trim_moment_change`, `trim_repeat_similarity`, `trim_max_seconds`, `trim_talking` (first guesses until checked on real footage).

## Cut Dead Air from Timeline

- **Asks:** "Silences only" or "Silences and ums" (a pop-up when you run it).
- **Makes:** "<timeline> - Dead Air - Tightened" (what's left, in order, with a marker at each cut) and "<timeline> - Dead Air - Removed (Review)" (every cut, marked with why: blue = silence, red = um).
- **Silences:** quiet stretches over 0.6 s, judged against each clip's own speech level; 0.15 s is kept each side so words aren't clipped. Brief background sounds (chatter, a cough) don't break a pause.
- **Ums:** found by sound only, as a voice holding one pitch and tone longer than a normal syllable. Long ums are caught; quick ones are missed; a stretched word or a held note in background music can be caught, so check the review timeline.
- **Leaves alone:** clips with no clear talking or no sound (kept whole). Checks clips on V1, using their own camera sound.
- **Tune it:** the `silence_*`, `speech_min_voiced` and `um_*` lines in `settings.txt`.
- **Log of the last run:** `deadair-last-run.log`.

## Ideas discussed, not built yet

- **Move Unused Footage** (decided 11-23, to build): at the end of a project, moves the real files no timeline uses into a "Not used" folder to delete by hand. Brief in `HANDOFF.md`.
- **Bin sorter:** sorts whole clips into Selects / Dead Footage bins with markers on the good stretches (no timeline needed).
- **Windows versions** of Make Vertical Timeline, Make Highlight Reel and Cut Dead Air (the Mac ones use Apple's Vision and audio tools; Cut Dead Air would port most easily).

## Files

- Installers to share: `dist/Cut Bad Footage.zip` (Mac, all four scripts) and `dist/Cut Bad Footage (Windows).zip` (Cut Bad Footage only).
- Rebuild them after changes: `package.sh` (Mac) and `windows/package-windows.sh`.
- Install on this Mac: `install.sh`.
