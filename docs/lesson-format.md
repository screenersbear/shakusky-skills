# Lesson format: how a plugin teaches Mother

One shared way for every plugin and script to write down the owner's natural choices (keeps, cuts, picks,
ratings, changes) so Mother can learn from them. The plugin does the noticing; Mother does the learning,
later and on its own time.

This is a copy of the format Mother reads. If the two ever differ, Mother's own copy wins.

## Rules every plugin keeps

1. **Invisible.** Writing a note never adds a click, a wait or a pop-up. A note is one line added to a file
   on the same Mac. If it fails (no folder, full disk), that note is simply not written.
2. **The plugin never waits on Mother.** Mother can be off, missing or never installed: the plugin works
   exactly as before.
3. **Only short plain words and small values.** Never footage, a transcript, a picture, an email body or a
   chat. A file name, a format, a look's name, a star count, a choice from a list: yes.
4. **The owner can see it and switch it off.** Each plugin has a way to show every kind of information it
   records, in plain words, with an On/Off switch for each. Every kind is **on** when installed. A kind
   switched off writes nothing at all.
5. **Only ever added to.** Plugins append lines; they never rewrite or delete Mother's files.

## Where the files go

One shared folder on the Mac, never in a cloud drive:

    ~/Library/Application Support/shakusky-brain/connected/        (or $BRAIN_CONNECTED_DIR)
      <app-id>/app.json        who the plugin is, its kinds and switches
      <app-id>/notes.jsonl     short lessons Mother reads
      <app-id>/answers.jsonl   the owner's answers to the plugin's rules and questions
      <app-id>/actions.jsonl   one line per organic action, the full record
      inbox/                   files handed over in one piece, for Mother to sort

`<app-id>` is lowercase letters, digits and dashes: `capture-one`, `resolve`, `cull-assist`.

## app.json

    { "id": "capture-one", "name": "Capture One", "blurb": "…", "popups": "own",
      "kinds": [ { "id": "ratings", "name": "Ratings", "says": "The star rating you give a frame.", "on": true } ] }

`kinds` lists what the plugin records, each with a short `id`, a `name`, `says` (one sentence: exactly what
is written) and `on` (the switch). The plugin rewrites `app.json` when a switch is flipped.

## notes.jsonl (format v1)

One JSON object a line:

    { "v": 1, "at": "2026-11-28T03:20:00Z", "kind": "lesson", "id": "ratings:portrait", "text": "Close portraits get 4 stars or more most often (12 of 20).", "topic": "ratings", "about": "Close portrait" }

- `kind`: `lesson` (`text`), `rule` (`ask`, a yes or no; counts once the owner says yes; may carry `effect`)
  or `question` (`ask`, for the owner's own words).
- `id`: up to 80 of `A-Z a-z 0-9 : . _ -`. A newer note with the same id replaces the older one, so a running
  tally keeps one id and stays one lesson.
- `text` / `ask` / `topic` / `about`: plain words, up to 240 characters (`about` up to 80).
- `topic`: the id of the kind the note belongs to, so a switched-off kind's notes can be told apart.
- No other fields: Mother refuses a line with a field it does not know.

## actions.jsonl (the full record)

One line per organic action, written the moment it happens:

    { "v": 1, "at": "2026-11-28T03:21:07Z", "app": "capture-one", "kind": "ratings", "action": "rate", "item": "frame-0142", "context": { "stars": 4 } }

- `kind`: one of the plugin's kinds in `app.json`.
- `action`: a short verb: `keep`, `cut`, `pick`, `rate`, `change`, `move`, `add`, `remove`, `accept`, `send`,
  `open`, `other`.
- `item`: what it was done to, up to 80 characters: a file name, a format, a look.
- `context`: optional, a flat object of plain values (strings up to 80 characters, numbers, true or false),
  up to 400 characters in all. Never content.
- A plugin may keep its own file trimmed to its newest lines; Mother keeps what it has read.

## Handing over one file (the inbox)

A plugin that can't write into the app folders (a script that runs somewhere else, or one that only writes
at the end of a session) hands everything over as one file, `<app-id>.brain.json`:

    { "v": 1, "app": { ...app.json... }, "notes": [ ... ], "actions": [ ... ] }

Dropped into `connected/inbox/` (any name ending in `.brain.json`; the scripts here write `<app-id>-<time>.brain.json`, a new file each run), Mother moves its lines into the plugin's folder (skipping any it already has,
by `at` + `action` + `item`) and moves the file to `inbox/done/`.

## Checking a plugin (three checks each one passes)

1. Run it with sample actions: every keep, cut, pick and change lands as a line.
2. Switch one kind off: that kind stops being written; the others carry on.
3. Mother off or absent (no folder): the plugin works exactly as before, with no slowdown.
