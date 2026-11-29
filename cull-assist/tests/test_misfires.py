import pytest
from conftest import histogram

from cullassist import misfires


def frame(time, mean, fired=True, iso=800, shutter=0.00625, aperture=2.8):
    return {"time": time, "histogram": histogram(mean), "flash_fired": fired,
            "iso": iso, "shutter": shutter, "aperture": aperture}


def test_brightness_is_measured_in_linear_light():
    assert misfires.linear_brightness(histogram(255)) == pytest.approx(1.0)
    assert misfires.linear_brightness(histogram(0)) == 0.0
    assert misfires.linear_brightness([0] * 256) == 0.0
    # one stop of light is about 1.36 times the 0-255 number in the middle of the range
    assert misfires.linear_brightness(histogram(186)) == pytest.approx(2 * misfires.linear_brightness(histogram(136)), rel=0.03)


def test_a_dark_shot_between_flash_shots_gets_its_gap_in_stops(config):
    shots = [frame(0, 186), frame(2, 136, fired=False), frame(4, 186)]
    misfires.darkness_gaps(shots, config)
    assert shots[1]["misfire_gap"] == pytest.approx(1.0, abs=0.05)
    assert shots[0]["misfire_gap"] == pytest.approx(0.0, abs=0.01)  # compared with the next flash shot


def test_the_darker_neighbour_counts_so_a_change_of_scene_is_not_a_misfire(config):
    shots = [frame(0, 250), frame(2, 100), frame(4, 110)]
    misfires.darkness_gaps(shots, config)
    assert shots[1]["misfire_gap"] < 0.5


def test_only_flash_shots_with_the_same_settings_close_in_time_are_compared(config):
    shots = [frame(0, 250, fired=False), frame(1, 250, iso=1600), frame(2, 60), frame(20, 250),
             frame(3, 250, shutter=None)]
    misfires.darkness_gaps(shots, config)
    assert shots[2]["misfire_gap"] is None
    assert shots[4]["misfire_gap"] is None
    no_time = frame(None, 60)
    misfires.darkness_gaps([no_time], config)
    assert no_time["misfire_gap"] is None


def test_is_misfire_uses_the_smaller_gap_only_when_the_flash_did_not_fire(config):
    assert misfires.is_misfire(3.0, True, config)
    assert not misfires.is_misfire(1.0, True, config)
    assert misfires.is_misfire(1.0, False, config)
    assert not misfires.is_misfire(1.0, None, config)
    assert not misfires.is_misfire(None, False, config)
