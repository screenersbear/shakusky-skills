"""Turns measurements into a verdict. REJECT is for clear technical failures only; REVIEW is for
borderline focus and badly lit faces; everything else is KEEP. Closed eyes don't change the
verdict: they are marked purple instead."""

from .measure import clipped_pct
from .misfires import is_misfire

REJECT, REVIEW, KEEP, SKIPPED = "REJECT", "REVIEW", "KEEP", "SKIPPED"


BRIGHTNESS_REFERENCE = 120  # a typical well-lit face, in average brightness (0-255)
MAX_BRIGHTNESS_BOOST = 6.0  # dim faces count up to this many times sharper, no more (noise)


def face_brightness(face):
    hist = face.get("histogram")
    return clipped_pct(hist, 0, 255)[2] if hist else None


def adjusted_eye_sharpness(face):
    """Eye sharpness, boosted for dim faces. Sharpness measures lower in low light even when
    the focus is right (it grows with contrast squared), so a dim face would otherwise look
    soft. Bright faces are never marked down."""
    raw, mean = face.get("eye_sharpness"), face_brightness(face)
    if raw is None:
        return None
    if not mean:
        return raw
    boost = min(MAX_BRIGHTNESS_BOOST, max(1.0, (BRIGHTNESS_REFERENCE / mean) ** 2))
    return raw * boost


def subject_face(faces, settings):
    """The main face, the one the shot was focused on: of the faces big enough to judge, the one
    with the sharpest eyes. None when no face is big enough."""
    judged = [f for f in faces if f["size"] >= settings.focus.min_face_size and f.get("eye_sharpness") is not None]
    return max(judged, key=adjusted_eye_sharpness) if judged else None


def scores(result, settings):
    """The numbers a verdict is based on, worked out with the current thresholds."""
    e = settings.exposure
    black, white, mean = clipped_pct(result["histogram"], e.black_level, e.white_level)
    faces = result.get("faces") or []
    subject = subject_face(faces, settings)
    face_white = face_mean = None
    if subject and subject.get("histogram"):
        _, face_white, face_mean = clipped_pct(subject["histogram"], e.black_level, e.white_level)
    ratio = subject.get("eye_ratio") if subject else None
    main_closed, co_closed = closed_eyes(faces, subject, settings)
    return {
        "black_pct": black,
        "white_pct": white,
        "mean": mean,
        "face_white_pct": face_white,
        "face_mean": face_mean,
        "subject": faces.index(subject) if subject else None,
        "eye_sharpness": adjusted_eye_sharpness(subject) if subject else None,
        "eye_sharpness_raw": subject["eye_sharpness"] if subject else None,
        "face_sharpness": subject.get("face_sharpness") if subject else None,
        "subject_eye_ratio": ratio,
        "focus_score": adjusted_eye_sharpness(subject) if subject else result["centre_sharpness"],
        "main_eyes_closed": main_closed,
        "co_subjects_eyes_closed": co_closed,
        "eyes_closed": main_closed or co_closed > 0,
    }


def closed_eyes(faces, subject, settings):
    """(main face has closed eyes, how many co-subjects do). Co-subjects are the other faces at
    least eyes.co_subject_size of the main face's size, like the other half of a couple. Faces
    smaller than eyes.min_face_size of the picture are never checked."""
    if subject is None:
        return False, 0
    e = settings.eyes

    def closed(face):
        ratio = face.get("eye_ratio")
        return face["size"] >= e.min_face_size and ratio is not None and ratio < e.closed_below

    co_subjects = [f for f in faces if f is not subject and f["size"] >= e.co_subject_size * subject["size"]]
    return closed(subject), sum(1 for f in co_subjects if closed(f))


def misfire_reason(s, settings, flash_fired, misfire_gap):
    e = settings.exposure
    no_flash = "; the flash did not fire" if flash_fired is False else ""
    if s["mean"] < e.misfire_mean_below and s["black_pct"] >= e.misfire_black_pct:
        return f"Near black, likely a flash misfire (average brightness {s['mean']:.0f}{no_flash})"
    if is_misfire(misfire_gap, flash_fired, settings):
        return f"Flash misfire: {misfire_gap:.1f} stops darker than the flash shots around it{no_flash}"
    return None


def exposure_reasons(s, settings):
    """(reject reasons, review reasons) about blown highlights and the main face's light."""
    e = settings.exposure
    reject, review = [], []
    if s["face_mean"] is not None and s["face_mean"] < e.face_dark_review_mean:
        review.append(f"Dark face (average brightness {s['face_mean']:.0f})")
    if s["white_pct"] >= e.blown_reject_pct:
        reject.append(f"Blown out ({s['white_pct']:.0f}% clipped white)")
    elif s["face_white_pct"] is not None and s["face_white_pct"] >= e.face_blown_reject_pct:
        reject.append(f"Face blown out ({s['face_white_pct']:.0f}% clipped white)")
    elif s["face_white_pct"] is not None and s["face_white_pct"] >= e.face_blown_review_pct:
        review.append(f"Bright face ({s['face_white_pct']:.0f}% clipped white)")
    return reject, review


def focus_reasons(s, result, settings):
    """(reject reasons, review reasons) about focus."""
    f = settings.focus
    if s["eye_sharpness"] is None:
        if s["focus_score"] < f.no_face_review_below:
            what = "Faces too small to judge" if result.get("faces") else "No face"
            return [], [f"{what}; soft overall (centre sharpness {s['focus_score']:.0f})"]
        return [], []
    if s["main_eyes_closed"]:
        return [], []  # closed eyes show no detail to judge focus on; they are marked purple instead
    eye = s["eye_sharpness"]
    dark_face = s["face_mean"] is not None and s["face_mean"] < settings.exposure.face_dark_review_mean
    squint = s["subject_eye_ratio"] is not None and s["subject_eye_ratio"] < f.squint_ratio
    if dark_face or squint:
        # A dim face or a nearly closed eye shows too little detail to call it a miss.
        if eye < f.eye_review_below:
            why = "the face is dark" if dark_face else "the eyes are nearly closed"
            return [], [f"Eyes look soft; hard to be sure because {why} (eye sharpness {eye:.0f})"]
        return [], []
    if eye < f.eye_reject_below:
        return [f"Missed focus on the face (eye sharpness {eye:.0f})"], []
    if eye < f.eye_review_below:
        return [], [f"Borderline focus on the face (eye sharpness {eye:.0f})"]
    return [], []


def classify(result, settings, flash_fired=None, misfire_gap=None):
    """Returns (verdict, list of reasons in plain words, scores)."""
    if "error" in result:
        return SKIPPED, [result["error"]], {}
    s = scores(result, settings)
    misfire = misfire_reason(s, settings, flash_fired, misfire_gap)
    if misfire:
        return REJECT, [misfire], s
    reject, review = exposure_reasons(s, settings)
    focus_reject, focus_review = focus_reasons(s, result, settings)
    reject, review = reject + focus_reject, review + focus_review
    if reject:
        return REJECT, reject + review, s
    if review:
        return REVIEW, review, s
    return KEEP, [], s
