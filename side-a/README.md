# Side A: notes for Mother (spec; built 2026-11-30)

Side A is the owner's cassette-and-radio phone app: it records voice and music to "tape" and makes mixes for
radio. This is the spec its "Notes for Mother" part follows, so it plugs into Mother with nothing to change on
Mother's side. Built in Side A on 2026-11-30 (Settings > Notes for Mother; kinds recordings, mixes and looks; the
`notes` kind waits until tapes have notes). Mother already shows a **Side A** row in its Sources view
(waiting until the first note arrives).

It follows `../docs/lesson-format.md` (app id `side-a`), the same pattern as Rough Cut.

## The switch and the menu

- One **Notes for Mother** switch in Side A's settings, **on** when installed.
- Under it, a menu listing every kind of information below in plain words, with an On/Off switch for each.
  Every kind is on to start. A kind switched off writes nothing.
- Writing a note never adds a click, a wait or a pop-up, and Side A works the same with Mother off or missing.

## What it records

| Kind | Name | What is written |
| --- | --- | --- |
| `mixes` | Mixes | A mix's name, its tracklist in order (title and artist, as typed on the tape label), its length, each transition (cut, fade or talk-over, and how many seconds), and what was skipped or cut while building it. |
| `recordings` | Recordings | A recording's title, its length and whether it is music or voice. Never the audio. |
| `notes` | Your notes | The short note he writes on a tape or a mix (up to 240 characters). |

Never written: the sound of any recording, the words of a voice message, other people's names or words,
contacts, locations or anything from the phone outside Side A.

## How it hands notes over

Phone apps can't reach the Mac's support folder, so Side A hands over whole files, the same way the
Capture One and Resolve scripts do: one `side-a-<YYYYMMDDTHHMMSSZ>.brain.json` dropped into
`connected/inbox/` (by AirDrop, Files or iCloud Drive to the Mac, then moved there by the owner or a small
Mac helper). The file is

    { "v": 1, "app": { app.json, as in lesson-format.md },
      "notes":   [ { "v": 1, "at": "…", "kind": "lesson", "id": "mixes:sunday-radio", "text": "…", "topic": "mixes", "about": "Sunday radio" } ],
      "actions": [ { "v": 1, "at": "…", "app": "side-a", "kind": "mixes", "action": "skipped", "item": "Track 4", "context": "mix=Sunday radio; at=12:40" } ] }

Example lessons it can send:

- `mixes`: "Sunday radio (42 min): 11 tracks, slow to fast, fades of about 4 s, two tracks skipped after a few seconds."
- `recordings`: "Kitchen tape (6 min, music)."
- `notes`: "About Sunday radio: for the drive to the coast."

## What Mother does with it

The notes become lessons under the Side A source. His own Side A mixes and recordings are the safest music for his
videos (no other artist's claim), so when Mother suggests music for a Rough Cut edit it puts tracks he marks as
his own or licensed first, and Side A's mix lessons tell it the pace and order he likes.

## Not built here

Side A itself, and the helper that moves its files to the inbox. When Side A gets its code, build the switch,
the menu and the hand-over above, with tests that every switched-off kind writes nothing.
