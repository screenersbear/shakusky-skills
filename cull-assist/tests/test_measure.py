import cv2
import numpy as np

from cullassist import measure


def checkerboard(size=200, square=4):
    y, x = np.indices((size, size))
    return (((x // square + y // square) % 2) * 255).astype(np.uint8)


def test_flat_image_has_no_sharpness_and_blur_lowers_it():
    assert measure.laplacian_variance(np.full((50, 50), 128, np.uint8)) == 0
    sharp = checkerboard()
    blurred = cv2.GaussianBlur(sharp, (0, 0), 3)
    assert measure.laplacian_variance(sharp) > 10 * measure.laplacian_variance(blurred)


def test_region_sharpness_crops_shrinks_and_rejects_tiny_boxes():
    image = checkerboard(400)
    assert measure.region_sharpness(image, (10, 10, 4, 4), 160) is None
    assert measure.region_sharpness(image, (0, 0, 400, 100), 160) > 0
    assert measure.crop(image, (-20, -20, 60, 60)).shape == (40, 40)


def test_shrink_never_scales_up():
    small = np.zeros((100, 50), np.uint8)
    assert measure.shrink(small, 1000) is small
    assert measure.shrink(np.zeros((400, 200), np.uint8), 100).shape == (100, 50)


def test_eye_boxes_sit_on_the_eyes_and_eye_sharpness_takes_the_sharper_eye():
    face = {"box": (100, 100, 200, 240), "right_eye": (150.0, 180.0), "left_eye": (250.0, 180.0)}
    right, left = measure.eye_boxes(face)
    assert right[0] + right[2] / 2 == 150 and left[0] + left[2] / 2 == 250
    image = np.full((400, 400), 128, np.uint8)
    image[150:210, 210:290] = checkerboard(80)[:60, :80]  # only the left eye area has detail
    assert measure.eye_sharpness(image, face) == measure.region_sharpness(image, left, 160)
    nowhere = {"box": (0, 0, 10, 10), "right_eye": (-500.0, -500.0), "left_eye": (-400.0, -500.0)}
    assert measure.eye_sharpness(image, nowhere) is None


def test_centre_detail_counts_more_than_edge_detail():
    centre = np.full((600, 800), 128, np.uint8)
    edge = centre.copy()
    centre[200:300, 300:400] = checkerboard(100)  # one tile next to the middle
    edge[0:100, 0:100] = checkerboard(100)
    assert measure.centre_weighted_sharpness(centre) > 2 * measure.centre_weighted_sharpness(edge)


def test_histogram_and_clipping():
    gray = np.array([[0, 0, 255, 128]], np.uint8)
    hist = measure.histogram(gray)
    assert len(hist) == 256 and hist[0] == 2
    black, white, mean = measure.clipped_pct(hist, 8, 250)
    assert (black, white) == (50.0, 25.0) and round(mean, 2) == 95.75
    assert measure.clipped_pct([0] * 256, 8, 250) == (0.0, 0.0, 0.0)


def test_perceptual_hash_matches_alike_and_separates_different_pictures():
    a = cv2.GaussianBlur(checkerboard(256, 32), (0, 0), 2)
    brighter = cv2.add(a, 10)
    noise = np.random.default_rng(5).integers(0, 255, (256, 256)).astype(np.uint8)
    other = cv2.GaussianBlur(noise, (0, 0), 12)
    ha, hb, hc = (measure.perceptual_hash(x) for x in (a, brighter, other))
    assert measure.hash_distance(ha, hb) <= 4
    assert measure.hash_distance(ha, hc) > 14
