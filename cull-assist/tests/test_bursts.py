from conftest import shot

from cullassist import bursts


def test_close_alike_shots_form_a_burst_and_singles_get_no_label(config):
    shots = [shot("a", time=0), shot("b", time=0.5), shot("c", time=1.0), shot("d", time=30)]
    groups = bursts.group(shots, config)
    assert [[s["name"] for s in g] for g in groups] == [["a", "b", "c"]]
    assert [s["burst"] for s in shots] == ["Burst 01", "Burst 01", "Burst 01", ""]
    assert shots[0]["burst_size"] == 3 and shots[3]["burst_size"] == 1


def test_burst_numbers_follow_time_and_widen_past_99(config):
    shots = []
    for n in range(100):
        shots += [shot(f"{n}a", time=n * 10), shot(f"{n}b", time=n * 10 + 0.5)]
    bursts.group(shots, config)
    assert shots[0]["burst"] == "Burst 001" and shots[-1]["burst"] == "Burst 100"


def test_different_looking_shots_split_a_burst(config):
    shots = [shot("a", time=0, hash_hex="0" * 16), shot("b", time=0.3, hash_hex="f" * 16)]
    assert bursts.group(shots, config) == []


def test_shots_without_capture_time_are_singles(config):
    shots = [shot("a", time=None), shot("b", time=None)]
    assert bursts.group(shots, config) == []


def test_each_burst_keeps_its_best_usable_shot(config):
    plain = [shot("a", "REJECT", eye=2000), shot("b", eye=300), shot("c", "REVIEW", eye=900)]
    sharpest = [shot("d", eye=400), shot("e", eye=700), shot("f", "REJECT")]
    closed = [shot("g", eye=900), shot("h", eye=100)]
    closed[0]["scores"]["eyes_closed"] = True
    maybes = [shot("i", "REVIEW", eye=100), shot("j", "REVIEW", eye=200)]
    centre = [shot("k", eye=None), shot("l", eye=None)]
    centre[1]["scores"]["focus_score"] = 50
    none = [shot("m", "REJECT"), shot("n", "SKIPPED")]
    bursts.mark_keepers([plain, sharpest, closed, maybes, centre, none])
    every = plain + sharpest + closed + maybes + centre + none
    assert [s["name"] for s in every if s["keep"]] == ["b", "e", "h", "j", "l"]
