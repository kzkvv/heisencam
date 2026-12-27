from unittest import TestCase, main

import cv2
import numpy as np

from frigate.util.image import yuv_crop_and_resize, yuv_region_2_rgb


class TestYuvRegion2RGB(TestCase):
    def setUp(self):
        self.bgr_frame = np.zeros((100, 200, 3), np.uint8)
        self.bgr_frame[:] = (0, 0, 255)
        self.bgr_frame[5:55, 5:55] = (255, 0, 0)
        # cv2.imwrite(f"bgr_frame.jpg", self.bgr_frame)
        self.yuv_frame = cv2.cvtColor(self.bgr_frame, cv2.COLOR_BGR2YUV_I420)

    def test_in_frame_crop_preserves_all_planes(self):
        frame = np.arange(24 * 16, dtype=np.uint8).reshape(24, 16)
        cropped = yuv_crop_and_resize(frame, (4, 4, 12, 12))

        # I420 stores two rows of each half-resolution plane per packed row.
        np.testing.assert_array_equal(cropped[:8], frame[4:12, 4:12])
        for src, dst in ((16, 8), (20, 10)):
            plane = frame[src : src + 4].reshape(8, 8)
            np.testing.assert_array_equal(
                cropped[dst : dst + 2].reshape(4, 4), plane[2:6, 2:6]
            )

    def test_partial_crop_pads_all_planes(self):
        frame = np.full((24, 16), 200, dtype=np.uint8)
        for region, rows, columns in (
            ((-4, -4, 4, 4), slice(4, 8), slice(4, 8)),
            ((12, 12, 20, 20), slice(0, 4), slice(0, 4)),
            ((0, 0, 4, 8), slice(0, 8), slice(0, 4)),
        ):
            with self.subTest(region=region):
                cropped = yuv_crop_and_resize(frame, region)
                inside = np.zeros((8, 8), dtype=bool)
                inside[rows, columns] = True
                np.testing.assert_array_equal(cropped[:8], np.where(inside, 200, 16))
                chroma = np.where(inside[::2, ::2], 200, 128)
                np.testing.assert_array_equal(cropped[8:10].reshape(4, 4), chroma)
                np.testing.assert_array_equal(cropped[10:12].reshape(4, 4), chroma)

    def test_crop_yuv(self):
        cropped = yuv_region_2_rgb(self.yuv_frame, (10, 10, 50, 50))
        # ensure the upper left pixel is blue
        assert np.all(cropped[0, 0] == [0, 0, 255])

    def test_crop_yuv_out_of_bounds(self):
        cropped = yuv_region_2_rgb(self.yuv_frame, (0, 0, 200, 200))
        # cv2.imwrite(f"cropped.jpg", cv2.cvtColor(cropped, cv2.COLOR_RGB2BGR))
        # ensure the upper left pixel is red
        # the yuv conversion has some noise
        assert np.all(cropped[0, 0] == [255, 1, 0])
        # ensure the bottom right is black
        assert np.all(cropped[199, 199] == [0, 0, 0])

    def test_crop_yuv_portrait(self):
        bgr_frame = np.zeros((1920, 1080, 3), np.uint8)
        bgr_frame[:] = (0, 0, 255)
        bgr_frame[5:55, 5:55] = (255, 0, 0)
        # cv2.imwrite(f"bgr_frame.jpg", self.bgr_frame)
        yuv_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YUV_I420)

        yuv_region_2_rgb(yuv_frame, (0, 852, 648, 1500))
        # cv2.imwrite(f"cropped.jpg", cv2.cvtColor(cropped, cv2.COLOR_RGB2BGR))


if __name__ == "__main__":
    main(verbosity=2)
