# DaVinci Resolve: resolve-brain

A Python script for DaVinci Resolve (**Workspace > Scripts > Utility > resolve-brain**) that reads the current
project's timelines and hands short notes to Mother's inbox in the format in `../docs/lesson-format.md`,
app id `resolve`.

## What it records (each kind has a switch, all on to start)

| Kind | What is written |
| --- | --- |
| `timelines` | Each timeline's name, frame rate, number of shots, length and average shot length. |
| `cuts` | Each shot's clip name, track and how many frames you kept (up to 300 shots a timeline). |
| `markers` | Each marker's frame, colour, name and your short note. |
| `grades` | How many colour nodes each shot has, and the LUT's file name if there is one. |

A timeline is sent again only when it changed since the last run. It reads only: never footage, a still, a
transcript, a path or the project file, and it changes nothing in Resolve.

    python3 "~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/resolve-brain.py" kinds
    python3 "~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/resolve-brain.py" switch grades off

## Install

    bash resolve/install.sh

Restart Resolve once so the menu lists it.

## Tests

    python3 -m unittest discover -s resolve/tests

Tested with a stand-in Resolve built from the calls in Resolve's scripting README (timelines, tracks, items,
markers, node graphs, LUTs). A run inside Resolve on a real project is the next check.
