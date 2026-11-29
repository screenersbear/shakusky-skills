from conftest import face, result

from cullassist import classify
from cullassist.classify import KEEP, REJECT, REVIEW, SKIPPED


def verdict(res, config, flash=None, gap=None):
    return classify.classify(res, config, flash, gap)


def test_sharp_well_lit_face_is_keep(config):
    v, reasons, s = verdict(result(faces=[face()]), config)
    assert (v, reasons) == (KEEP, [])
    assert s["subject"] == 0 and s["eye_sharpness"] == 800 and s["eyes_closed"] is False


def test_unreadable_file_is_skipped(config):
    assert verdict({"error": "No preview"}, config)[:2] == (SKIPPED, ["No preview"])


def test_near_black_shot_is_a_misfire_and_says_the_flash_did_not_fire(config):
    v, reasons, _ = verdict(result(mean=10, black_pct=80), config, flash=False)
    assert v == REJECT
    assert "flash misfire" in reasons[0] and "did not fire" in reasons[0]


def test_misfire_is_the_only_reason_given(config):
    _, reasons, _ = verdict(result(mean=10, black_pct=80, centre=1, faces=[face(eye=50, brightness=20)]), config)
    assert len(reasons) == 1


def test_much_darker_than_the_flash_shots_around_it_is_a_misfire_whatever_the_camera_says(config):
    v, reasons, _ = verdict(result(mean=50), config, flash=True, gap=3.0)
    assert v == REJECT and reasons == ["Flash misfire: 3.0 stops darker than the flash shots around it"]
    assert verdict(result(mean=50), config, flash=True, gap=2.0)[0] == KEEP


def test_a_small_gap_is_enough_when_the_camera_says_the_flash_did_not_fire(config):
    v, reasons, _ = verdict(result(mean=50), config, flash=False, gap=0.7)
    assert v == REJECT and reasons[0].endswith("the flash did not fire")
    assert verdict(result(mean=50), config, flash=False, gap=0.3)[0] == KEEP
    assert verdict(result(mean=50), config, flash=False, gap=None)[0] == KEEP


def test_dark_or_bright_whole_shots_are_not_flagged_only_blown_ones(config):
    assert verdict(result(mean=30), config)[0] == KEEP
    assert verdict(result(white_pct=35), config)[0] == KEEP
    v, reasons, _ = verdict(result(white_pct=80), config)
    assert v == REJECT and reasons[0].startswith("Blown out")


def test_blown_face_is_reject_and_bright_face_is_review(config):
    blown = face()
    blown["histogram"][255], blown["histogram"][120] = 6000, 4000
    assert verdict(result(faces=[blown]), config)[0] == REJECT
    bright = face()
    bright["histogram"][255], bright["histogram"][120] = 2000, 8000
    v, reasons, _ = verdict(result(faces=[bright]), config)
    assert v == REVIEW and reasons[0].startswith("Bright face")


def test_dark_face_is_review(config):
    v, reasons, _ = verdict(result(faces=[face(brightness=30, eye=2000)]), config)
    assert v == REVIEW and reasons == ["Dark face (average brightness 30)"]


def test_missed_focus_on_a_well_lit_face_is_reject(config):
    v, reasons, _ = verdict(result(faces=[face(eye=100)]), config)
    assert v == REJECT and reasons == ["Missed focus on the face (eye sharpness 100)"]


def test_borderline_focus_is_review(config):
    v, reasons, _ = verdict(result(faces=[face(eye=250)]), config)
    assert v == REVIEW and reasons[0].startswith("Borderline focus")


def test_soft_eyes_on_a_dark_face_are_never_rejected(config):
    v, reasons, _ = verdict(result(faces=[face(eye=20, brightness=30)]), config)
    assert v == REVIEW
    assert any("the face is dark" in r for r in reasons)


def test_soft_nearly_closed_eyes_are_never_rejected(config):
    v, reasons, _ = verdict(result(faces=[face(eye=100, ratio=0.18)]), config)
    assert v == REVIEW and "the eyes are nearly closed" in reasons[0]
    assert verdict(result(faces=[face(eye=500, ratio=0.18)]), config)[0] == KEEP


def test_closed_eyes_on_the_main_face_are_noted_but_never_change_the_verdict(config):
    v, reasons, s = verdict(result(faces=[face(ratio=0.08, eye=60)]), config)
    assert (v, reasons) == (KEEP, []) and s["eyes_closed"] is True
    assert s["main_eyes_closed"] is True and s["co_subjects_eyes_closed"] == 0


def test_closed_eyes_on_a_co_subject_are_noted(config):
    partner = face(size=0.085, eye=300, ratio=0.05)
    subject = face(size=0.1, eye=900, ratio=0.3)
    v, _, s = verdict(result(faces=[subject, partner]), config)
    assert v == KEEP and s["subject"] == 0
    assert (s["eyes_closed"], s["main_eyes_closed"], s["co_subjects_eyes_closed"]) == (True, False, 1)


def test_faces_smaller_than_the_co_subject_share_are_not_checked(config):
    guest = face(size=0.075, eye=300, ratio=0.05)
    _, _, s = verdict(result(faces=[face(size=0.1), guest]), config)
    assert s["eyes_closed"] is False
    config.eyes.co_subject_size = 99
    _, _, s = verdict(result(faces=[face(size=0.12, eye=300, ratio=0.05), face(size=0.1)]), config)
    assert s["eyes_closed"] is False


def test_a_co_subject_blinking_never_changes_the_verdict(config):
    partner = face(size=0.1, eye=50, ratio=0.05)
    soft_subject = face(size=0.1, eye=100, ratio=0.3)
    partner["eye_sharpness"] = 90
    v, reasons, s = verdict(result(faces=[soft_subject, partner]), config)
    assert s["subject"] == 0 and s["co_subjects_eyes_closed"] == 1
    assert v == REJECT and reasons == ["Missed focus on the face (eye sharpness 100)"]


def test_no_main_face_means_no_eye_check(config):
    _, _, s = verdict(result(faces=[face(size=0.02, ratio=0.05)]), config)
    assert s["eyes_closed"] is False and s["co_subjects_eyes_closed"] == 0


def test_a_small_main_face_is_not_checked_for_closed_eyes(config):
    _, _, s = verdict(result(faces=[face(size=0.04, ratio=0.05)]), config)
    assert s["eyes_closed"] is True
    config.eyes.min_face_size = 0.05
    _, _, s = verdict(result(faces=[face(size=0.04, ratio=0.05)]), config)
    assert s["eyes_closed"] is False


def test_sharp_subject_wins_over_a_blurry_foreground_face(config):
    foreground = face(size=0.2, eye=40)
    subject = face(size=0.08, eye=900)
    v, _, s = verdict(result(faces=[foreground, subject]), config)
    assert v == KEEP and s["subject"] == 1


def test_faces_too_small_fall_back_to_centre_sharpness(config):
    v, reasons, s = verdict(result(faces=[face(size=0.02)], centre=10), config)
    assert s["eye_sharpness"] is None and s["focus_score"] == 10 and s["eyes_closed"] is False
    assert v == REVIEW and reasons[0].startswith("Faces too small to judge")


def test_no_face_soft_shot_is_review_never_reject(config):
    v, reasons, _ = verdict(result(centre=5), config)
    assert v == REVIEW and reasons[0].startswith("No face")


def test_dim_faces_count_sharper_up_to_six_times_and_bright_ones_never_less():
    assert classify.adjusted_eye_sharpness(face(eye=100, brightness=60)) == 400
    assert classify.adjusted_eye_sharpness(face(eye=100, brightness=20)) == 600
    assert classify.adjusted_eye_sharpness(face(eye=100, brightness=200)) == 100
    no_hist = face(eye=100)
    no_hist["histogram"] = None
    assert classify.adjusted_eye_sharpness(no_hist) == 100
    no_eye = face()
    no_eye["eye_sharpness"] = None
    assert classify.adjusted_eye_sharpness(no_eye) is None
