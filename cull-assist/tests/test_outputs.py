import csv

from conftest import shot
from PIL import Image

from cullassist import charts, contact_sheet, report_csv, session


def shots_with_thumbs(tmp_path):
    thumb = tmp_path / "cache.jpg"
    Image.new("RGB", (60, 40), "gray").save(thumb)
    a = shot("a.CR2", "REJECT", time=2.0)
    a["reasons"] = ["Missed focus on the face (eye sharpness 90)"]
    a["result"]["thumb"] = str(thumb)
    b = shot("b.CR2", time=1.0, eye=None)
    b["burst"], b["burst_size"], b["keep"] = "Burst 01", 3, True
    b["scores"]["eyes_closed"], b["misfire_gap"] = True, 0.4
    b["scores"]["main_eyes_closed"], b["scores"]["co_subjects_eyes_closed"] = True, 1
    b["shutter"] = 0.3
    skipped = shot("c.CR2", "SKIPPED", time=None)
    skipped["scores"], skipped["result"], skipped["reasons"] = {}, {"error": "x"}, ["No preview JPEG inside this file"]
    return [a, b, skipped]


def test_csv_has_a_row_per_shot_in_time_order(tmp_path):
    path = tmp_path / "report.csv"
    report_csv.write(shots_with_thumbs(tmp_path), path)
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    assert [r["file"] for r in rows] == ["b.CR2", "a.CR2", "c.CR2"]
    assert rows[1]["verdict"] == "REJECT" and rows[1]["mark"] == "purple" and rows[1]["why_mark"].startswith("Missed focus")
    assert rows[1]["reason"].startswith("Missed focus") and rows[1]["focus_judged_on"] == "eyes"
    assert rows[0]["keep_in_burst"] == "yes" and rows[0]["burst_size"] == "3" and rows[0]["mark"] == "purple"
    assert rows[0]["why_mark"] == "Eyes closed" and rows[0]["eyes_closed"] == "main face + 1 co-subject"
    assert "colour_tag" not in rows[0] and "keywords" not in rows[0] and rows[2]["mark"] == ""
    assert (rows[0]["shutter"], rows[1]["shutter"], rows[0]["stops_darker_than_flash_shots"]) == ("0.3", "1/160", "0.4")
    assert rows[2]["shutter"] == "1/160" and report_csv.shutter_text(None) == ""
    assert rows[0]["focus_judged_on"] == "centre" and rows[2]["focus_judged_on"] == ""


def test_counts():
    closed = shot("e")
    closed["scores"]["eyes_closed"] = True
    tally = session.counts([shot("a", "REJECT"), shot("b"), dict(shot("c"), keep=True, burst="Burst 01"),
                            dict(shot("d"), burst="Burst 01"), closed, shot("f", "REVIEW"), shot("g", "SKIPPED")])
    assert tally == {"REJECT": 1, "REVIEW": 1, "KEEP": 4, "SKIPPED": 1, "STAR": 2, "ORANGE": 1, "PURPLE": 2, "BLUE": 1,
                     "EYES": 1, "IN_BURSTS": 2, "BURSTS": 1}


def test_histogram_draws_bars_lines_and_handles_no_data():
    svg = charts.histogram("Eye sharpness", [30, 300, 3000, 3000], [(150, "Reject 150", "reject"),
                           (350, "Review 350", "review")], 20, 20000, log=True)
    assert svg.count('class="bar"') == 3 and "Reject 150" in svg and "Review 350" in svg
    assert charts.histogram("Brightness", [0, 255], [], 0, 255).count('class="bar"') == 2
    assert "No shots to show" in charts.histogram("Empty", [], [], 0, 1)
    assert charts.ticks_for(20, 20000, True) == [100, 1000, 10000]
    assert charts.label(0.25) == "0.25" and charts.label(0) == "0" and charts.label(12000) == "12,000"


def test_contact_sheet_groups_by_verdict_and_links_thumbnails(tmp_path, config):
    out = tmp_path / "report"
    out.mkdir()
    shots = shots_with_thumbs(tmp_path)
    page = contact_sheet.write(shots, config, tmp_path / "settings.toml", "Lindsey", "Sample", out).read_text()
    assert page.index('id="reject"') < page.index('id="keep"') < page.index('id="skipped"')
    assert "She would keep this one of the burst" in page and "Burst 01, 3 shots" in page and 'class="cmark purple"' in page
    assert "<b>0</b> 1 star" in page and "<b>2</b> purple" in page and 'class="box subject"' in page
    assert "Eyes closed (main face + 1 co-subject)" in page and "+0.4 stops" in page and "<b>1</b> eyes closed" in page
    assert len(list((out / "thumbs").iterdir())) == 1
    contact_sheet.write(shots, config, tmp_path / "settings.toml", "Lindsey", "Sample", out)  # re-run is fine
    assert contact_sheet.short_path("/elsewhere/s.toml") == "/elsewhere/s.toml"


def test_whose_eyes_were_closed():
    assert session.eyes_closed_on({"co_subjects_eyes_closed": 2}) == "2 co-subjects"
    assert session.eyes_closed_on({}) == ""
