"""Writes the contact sheet: an HTML page of thumbnails grouped by verdict, with every shot's
scores and charts of where the thresholds fall, for tuning the settings."""

import os
import shutil
from datetime import datetime
from html import escape
from pathlib import Path

from . import charts, tags
from .classify import KEEP, REJECT, REVIEW, SKIPPED
from .session import counts, eyes_closed_on

CSS = Path(__file__).with_name("contact_sheet.css")
SECTIONS = [(REJECT, "Reject", "Clear technical failures: missed focus, flash misfires, blown out"),
            (REVIEW, "Review", "Borderline focus, or a badly lit main face"),
            (KEEP, "Keep", "Nothing flagged"),
            (SKIPPED, "Not checked", "Files that couldn't be read")]


def link_thumb(shot, index, folder):
    """Hard-link the cached thumbnail into the report (no extra disk space), or copy it."""
    source = shot["result"].get("thumb")
    if not source or not Path(source).exists():
        return None
    target = folder / f"{index:04d}_{Path(shot['name']).stem}.jpg"
    if not target.exists():
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)
    return f"thumbs/{target.name}"


def boxes_html(shot):
    """Face and eye boxes, hidden until 'Show measured faces' is ticked (photos stay clean)."""
    faces = shot["result"].get("faces") or []
    subject = shot["scores"].get("subject") if shot["scores"] else None
    parts = []
    for i, face in enumerate(faces):
        css = "box subject" if i == subject else "box"
        parts.append(box_div(face["box"], css))
        if i == subject:
            parts.extend(box_div(b, "box eye") for b in face.get("eye_boxes", []))
    return "".join(parts)


def box_div(box, css):
    x, y, w, h = (v * 100 for v in box)
    return f'<span class="{css}" style="left:{x:.2f}%;top:{y:.2f}%;width:{w:.2f}%;height:{h:.2f}%"></span>'


def numbers_line(shot):
    s, r = shot["scores"], shot["result"]
    if not s:
        return ""
    bits = []
    if s.get("eye_sharpness") is not None:
        bits.append(f"Eyes {s['eye_sharpness']:,.0f}")
    else:
        bits.append(f"Centre {r['centre_sharpness']:,.0f}")
    if s.get("subject_eye_ratio") is not None:
        bits.append(f"Eye ratio {s['subject_eye_ratio']:.2f}")
    bits.append(f"Bright {s['mean']:.0f}")
    if shot.get("misfire_gap") is not None:
        bits.append(f"{shot['misfire_gap']:+.1f} stops")
    bits.append(f"Black {s['black_pct']:.0f}%")
    bits.append(f"White {s['white_pct']:.1f}%")
    return " · ".join(bits)


def card(shot, index, thumbs):
    src = link_thumb(shot, index, thumbs)
    image = (f'<span class="frame"><img loading="lazy" src="{src}" alt="{escape(shot["name"])}">'
             f'{boxes_html(shot)}</span>') if src else '<span class="frame empty"></span>'
    notes = []
    mark = tags.mark_for(shot)
    if mark:
        notes.append(f'<span class="cmark {mark.replace(" ", "-")}"><i></i>{escape(mark)}</span>')
    if shot.get("keep"):
        notes.append("She would keep this one of the burst")
    if shot["burst"]:
        notes.append(f'{shot["burst"]}, {shot["burst_size"]} shots')
    if shot["scores"].get("eyes_closed"):
        notes.append(f"Eyes closed ({eyes_closed_on(shot['scores'])})")
    keywords = f'<p class="keywords">{" · ".join(notes)}</p>' if notes else ""
    reasons = "".join(f"<li>{escape(r)}</li>" for r in shot["reasons"])
    return (f'<article class="card {shot["verdict"].lower()}">{image}'
            f'<h3>{escape(shot["name"])}</h3>{keywords}'
            f'<ul class="reasons">{reasons}</ul><p class="numbers">{numbers_line(shot)}</p></article>')


def tuning_charts(shots, settings):
    measured = [s for s in shots if s["scores"]]
    eyes = [s["scores"]["eye_sharpness"] for s in measured if s["scores"].get("eye_sharpness") is not None]
    centre = [s["result"]["centre_sharpness"] for s in measured if s["scores"].get("eye_sharpness") is None]
    ratios = [s["scores"]["subject_eye_ratio"] for s in measured if s["scores"].get("subject_eye_ratio") is not None]
    gaps = [s["misfire_gap"] for s in measured if s.get("misfire_gap") is not None]
    bright = [s["scores"]["mean"] for s in measured]
    f, e, m = settings.focus, settings.exposure, settings.misfires
    return "".join([
        charts.histogram("Eye sharpness", eyes, [(f.eye_reject_below, f"Reject {f.eye_reject_below:g}", "reject"),
                         (f.eye_review_below, f"Review {f.eye_review_below:g}", "review")],
                         20, 20000, log=True, note="[focus] eye_reject_below, eye_review_below"),
        charts.histogram("Main face eye ratio", ratios, [(settings.eyes.closed_below, f"Closed {settings.eyes.closed_below:g}",
                         "review")], 0, 0.5, note="[eyes] closed_below (marks the shot purple)"),
        charts.histogram("Stops darker than the flash shots around it", gaps,
                         [(m.gap_stops_no_flash, f"No flash {m.gap_stops_no_flash:g}", "reject"),
                          (m.gap_stops, f"Misfire {m.gap_stops:g}", "reject")], -2, 8,
                         note="[misfires] gap_stops, gap_stops_no_flash"),
        charts.histogram("Average brightness", bright, [(e.misfire_mean_below, f"Near black {e.misfire_mean_below:g}", "reject")],
                         0, 255, note="[exposure] misfire_mean_below"),
        charts.histogram("Centre sharpness, shots without a judged face", centre,
                         [(f.no_face_review_below, f"Review {f.no_face_review_below:g}", "review")], 5, 50000, log=True,
                         note="[focus] no_face_review_below"),
    ])


def short_path(path):
    path, home = str(Path(path).resolve()), str(Path.home())
    return "~" + path[len(home):] if path.startswith(home) else path


def write(shots, settings, settings_path, title, subtitle, folder):
    """Writes contact_sheet.html (and a thumbs folder) into `folder`. Returns its path."""
    thumbs = folder / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    tally = counts(shots)
    ordered = sorted(enumerate(shots), key=lambda p: (p[1]["time"] is None, p[1]["time"] or 0, p[1]["name"]))
    sections = []
    for verdict, name, blurb in SECTIONS:
        members = [(i, s) for i, s in ordered if s["verdict"] == verdict]
        if not members:
            continue
        cards = "".join(card(s, i, thumbs) for i, s in members)
        sections.append(f'<section id="{verdict.lower()}"><h2><i class="mark {verdict.lower()}"></i>{name} '
                        f'<span>{len(members)}</span></h2><p class="blurb">{blurb}</p><div class="grid">{cards}</div></section>')
    summary = " ".join(f'<a href="#{v.lower()}"><b>{tally[v]}</b> {n.lower()}</a>' for v, n, _ in SECTIONS[:3])
    summary += (f' <span><b>{tally["STAR"]}</b> 1 star</span> <span><b>{tally["ORANGE"]}</b> orange</span>'
                f' <span><b>{tally["PURPLE"]}</b> purple</span> <span><b>{tally["BLUE"]}</b> blue</span>'
                f' <span><b>{tally["EYES"]}</b> eyes closed</span>'
                f' <span><b>{tally["BURSTS"]}</b> bursts ({tally["IN_BURSTS"]} shots)</span>')
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · Cull Assist</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;600;800&display=swap" rel="stylesheet">
<style>{CSS.read_text(encoding="utf-8")}</style></head>
<body><header>
<p class="kicker">Cull Assist contact sheet</p><h1>{escape(title)}</h1><p class="sub">{escape(subtitle)}</p>
<p class="summary">{summary}</p>
<label class="toggle"><input type="checkbox" onchange="document.body.classList.toggle('show-boxes', this.checked)"> Show measured faces</label>
</header>
<section class="tuning"><h2>Tuning</h2>
<p class="blurb">Change the numbers in <code>{escape(short_path(settings_path))}</code>, save, and run the Sample script again.
Re-runs reuse the measurements, so they take seconds. Hover a bar to see its range.</p>
<div class="charts">{tuning_charts(shots, settings)}</div></section>
{"".join(sections)}
<footer>Made {datetime.now():%d %b %Y, %H:%M}. Cull Assist only reads your photos; it never moves, renames or deletes them.</footer>
</body></html>"""
    path = folder / "contact_sheet.html"
    path.write_text(page, encoding="utf-8")
    return path
