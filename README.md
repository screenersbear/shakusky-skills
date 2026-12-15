# shakusky skills

Plugins and scripts that work alongside **Mother**, a private home AI that runs on one Mac. Each piece here
watches ordinary work in another app (rating photos, cutting video) and writes short lesson notes that Mother
reads later to learn its owner's taste. Nothing here talks to the internet or to any AI company.

## What's here

| Folder | What it is | Status |
| --- | --- | --- |
| `capture-one/` | Notes for Mother: notes ratings, colour tags, picks and edits as you work. Runs on its own every few minutes while Capture One is open (and from its Scripts menu). | Built, tested on sample data |
| `resolve/` | A DaVinci Resolve Python script that reads timelines, cuts, markers and grades. | Built, tested on sample data |
| `resolve-dead-footage/` | Four DaVinci Resolve scripts (Cut Bad Footage, Cut Dead Air, Make Highlight Reel, Make Vertical Timeline) and the Swift helper that looks at the footage. `bash resolve-dead-footage/install.sh` builds the helper and puts them in Workspace > Scripts. What each does: `Scripts list.md`. The handoff stays in Google Drive. | Built (moved here from Google Drive, 2026-12-04) |
| `side-a/` | The spec for Side A's "Notes for Mother" (mixes, recordings, notes; never audio or other people's words). | Spec only: Side A has no code yet |
| `cull-assist/` | Cull Assist, a Capture One script that marks frames while culling (1 star, orange, purple, blue), and its report card, which grades those marks against your own stars once you rate a session and suggests better settings. | Built; report card tested on sample data |
| `terminal/` | Purge mockups (`purge-mockups.mjs`): lists old mockup rounds with their sizes and moves them to the Trash after your yes. `bash terminal/install.sh` copies it to `~/bin`. | Built (moved here from `~/bin`, 2026-12-02) |
| `hub.json` | What App Hub shows for this repo: its lines into Mother and every script, on the hub's SCRIPTS page. | Done |
| `shared/brain_inbox.py` | The one inbox writer the scripts share. | Built |
| `docs/lesson-format.md` | The shared note format every piece writes. | Done |

## How they talk to Mother

Every piece drops its notes into Mother's inbox folder on the same Mac:

    ~/Library/Application Support/shakusky-brain/connected/inbox/<app-id>-<time>.brain.json

The file format is in [`docs/lesson-format.md`](docs/lesson-format.md). Mother sorts the inbox on its own
time. If Mother is off or not installed, the plugin carries on exactly as before.

## Rules every piece keeps

- Short plain words and small values only: a star count, a pick, a look's name. Never pictures, footage or
  file contents.
- No extra clicks or pop-ups while you work.
- Every kind of note has an on/off switch.
- Nothing private in this repo: no names, emails, home folder paths, catalog locations, network addresses or keys.
  Settings like those live in a local settings file that stays off GitHub (see `.gitignore`).
