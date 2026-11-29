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


def test_green_only_for_the_single_keep_of_a_burst(config):
    lone = [shot("a", "REJECT"), shot("b"), shot("c", "REVIEW")]
    two = [shot("d"), shot("e"), shot("f", "REJECT")]
    none = [shot("g", "REJECT"), shot("h", "REVIEW")]
    bursts.mark_only_keep([lone, two, none])
    assert [s["name"] for s in lone + two + none if s["only_keep"]] == ["b"]
