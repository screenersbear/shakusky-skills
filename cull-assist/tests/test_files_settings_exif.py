import shutil
from datetime import datetime
from pathlib import Path

import pytest

from cullassist import exif, files, settings


def test_photos_are_found_but_mac_side_files_and_subfolders_are_not(tmp_path):
    for name in ["b.CR2", "a.cr2", "._a.CR2", "notes.txt", "c.JPG"]:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.CR2").write_bytes(b"x")
    assert [p.name for p in files.from_folder(tmp_path)] == ["a.cr2", "b.CR2", "c.JPG"]


def test_list_file_keeps_order_and_drops_repeats_and_non_photos(tmp_path):
    listing = tmp_path / "list.txt"
    listing.write_text("/x/b.CR2\n/x/a.CR2\n\n/x/b.CR2\n/x/readme.txt\n", encoding="utf-8")
    assert [str(p) for p in files.from_list(listing)] == ["/x/b.CR2", "/x/a.CR2"]


def test_sample_takes_runs_of_back_to_back_shots_across_the_session():
    paths = [Path(f"/s/IMG_{i:04d}.CR2") for i in range(1000)]
    picked = files.pick_sample(paths, 100, 10)
    numbers = [int(p.stem[4:]) for p in picked]
    assert len(picked) == 100 and numbers[:10] == list(range(10)) and numbers[-1] == 999
    assert files.pick_sample(paths[:50], 100, 10) == paths[:50]
    assert len(files.pick_sample(paths, 7, 1)) == 7


def test_settings_merge_overrides_converts_and_warns():
    defaults = {"focus": {"eye_reject_below": 150.0, "workers": 0}}
    merged, warnings = settings.merge(defaults, {"focus": {"eye_reject_below": 120, "workers": "lots", "nope": 1},
                                                 "extra": {}})
    assert merged["focus"] == {"eye_reject_below": 120.0, "workers": 0}
    assert len(warnings) == 3
    _, warnings = settings.merge(defaults, {"focus": 5})
    assert warnings == ["[focus] should be a section; ignored"]


def test_missing_settings_file_means_defaults_and_signature_tracks_face_settings(tmp_path, config):
    loaded, warnings = settings.load(tmp_path / "missing.toml")
    assert warnings == [] and loaded.focus.eye_reject_below == config.focus.eye_reject_below
    custom = tmp_path / "s.toml"
    custom.write_text("[faces]\nmin_confidence = 0.9\n", encoding="utf-8")
    assert settings.measurement_signature(settings.load(custom)[0]) != settings.measurement_signature(config)


def test_user_settings_are_made_once_and_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "USER_DIR", tmp_path)
    monkeypatch.setattr(settings, "USER_SETTINGS", tmp_path / "settings.toml")
    path = settings.ensure_user_settings()
    path.write_text("# mine\n", encoding="utf-8")
    settings.ensure_user_settings()
    assert path.read_text(encoding="utf-8") == "# mine\n"


@pytest.mark.parametrize("text, expected", [
    ("2026:11:14 19:32:37.53-05:00", datetime.fromisoformat("2026-11-14T19:32:37.530-05:00").timestamp()),
    ("2026:11:14 19:32:37", datetime(2026, 11, 14, 19, 32, 37).timestamp()),
    ("garbage", None), (None, None), (5, None),
])
def test_capture_times_parse(text, expected):
    assert exif.parse_time(text) == expected


def test_metadata_row_uses_subseconds_orientation_and_flash():
    row = {"DateTimeOriginal": "2026:11:14 19:32:37", "SubSecTimeOriginal": "53", "Orientation": 6, "Flash": 16}
    meta = exif.metadata_from_row(row)
    assert meta["time"] == datetime(2026, 11, 14, 19, 32, 37).timestamp() + 0.53
    assert (meta["orientation"], meta["flash_fired"]) == (6, False)
    assert exif.metadata_from_row({"Flash": 9})["flash_fired"] is True
    assert exif.metadata_from_row({}) == {"time": None, "orientation": 1, "flash_fired": None,
                                          "iso": None, "shutter": None, "aperture": None}


def test_metadata_row_reads_the_exposure_settings():
    meta = exif.metadata_from_row({"ISO": 800, "ExposureTime": 0.00625, "FNumber": 2.8})
    assert (meta["iso"], meta["shutter"], meta["aperture"]) == (800, 0.00625, 2.8)
    assert exif.metadata_from_row({"ISO": "800", "FNumber": True})["iso"] is None


def test_jpegs_are_read_directly_and_exiftool_is_found(tmp_path):
    jpeg = tmp_path / "a.jpg"
    jpeg.write_bytes(b"\xff\xd8 picture")
    reader = exif.PreviewReader.__new__(exif.PreviewReader)  # no ExifTool needed for a JPEG
    assert reader.read(jpeg) == b"\xff\xd8 picture"
    assert Path(exif.find_exiftool()).name == "exiftool"


@pytest.mark.skipif(not shutil.which("osascript"), reason="needs macOS")
def test_exiftool_reads_metadata_and_previews_from_a_real_file(tmp_path):
    from PIL import Image
    path = tmp_path / "shot.jpg"
    Image.new("RGB", (64, 48), "gray").save(path)
    tool = exif.find_exiftool()
    meta = exif.read_metadata(tool, [path])
    assert meta[str(path)]["orientation"] == 1
    assert exif.read_metadata(tool, []) == {}
    reader = exif.PreviewReader(tool)
    try:
        assert reader.run(["-ver"]).strip()[:2].isdigit()
        assert reader.read(tmp_path / "missing.CR2") is None
    finally:
        reader.close()
