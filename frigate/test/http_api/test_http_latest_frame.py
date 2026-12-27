import os
import shutil
from unittest.mock import MagicMock

import cv2
import numpy as np

from frigate.output.preview import PREVIEW_CACHE_DIR, PREVIEW_FRAME_TYPE
from frigate.test.http_api.base_http_test import AuthTestClient, BaseTestHttp


class TestHttpLatestFrame(BaseTestHttp):
    def setUp(self):
        super().setUp([])
        self.app = super().create_app()
        self.app.detected_frames_processor = MagicMock()

        if os.path.exists(PREVIEW_CACHE_DIR):
            shutil.rmtree(PREVIEW_CACHE_DIR)
        os.makedirs(PREVIEW_CACHE_DIR)

    def tearDown(self):
        if os.path.exists(PREVIEW_CACHE_DIR):
            shutil.rmtree(PREVIEW_CACHE_DIR)
        super().tearDown()

    def test_latest_frame_fallback_to_preview(self):
        camera = "front_door"
        self.app.detected_frames_processor.get_current_frame_with_time.return_value = (
            None,
            1234567891.0,
        )

        # 2. Create a dummy preview file
        dummy_frame = np.zeros((180, 320, 3), np.uint8)
        cv2.putText(
            dummy_frame,
            "PREVIEW",
            (50, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            (255, 255, 255),
            2,
        )
        preview_path = os.path.join(
            PREVIEW_CACHE_DIR, f"preview_{camera}-1234567890.0.{PREVIEW_FRAME_TYPE}"
        )
        cv2.imwrite(preview_path, dummy_frame)

        with AuthTestClient(self.app) as client:
            response = client.get(f"/{camera}/latest.webp?height=1080")
            assert response.status_code == 200
            image = cv2.imdecode(np.frombuffer(response.content, np.uint8), 1)
            assert image.shape[:2] == (180, 320)
            assert response.headers.get("X-Frigate-Offline") == "true"
            # Verify we got an image (webp)
            assert response.headers.get("content-type") == "image/webp"

    def test_latest_frame_no_fallback_when_live(self):
        camera = "front_door"
        dummy_frame = np.zeros((180, 320, 3), np.uint8)
        self.app.detected_frames_processor.get_current_frame_with_time.return_value = (
            dummy_frame,
            2000000000.0,
        )

        with AuthTestClient(self.app) as client:
            response = client.get(f"/{camera}/latest.webp?height=1080")
            assert response.status_code == 200
            image = cv2.imdecode(np.frombuffer(response.content, np.uint8), 1)
            assert image.shape[:2] == (180, 320)
            assert "X-Frigate-Offline" not in response.headers
            assert response.headers.get("X-HeisenCam-Frame-Time") == "2000000000.0"

    def test_wide_preview_checks_pixel_limit_before_capping_to_source(self):
        frame = np.zeros((480, 1920, 3), np.uint8)
        self.app.detected_frames_processor.get_current_frame_with_time.return_value = (
            frame,
            2000000000.0,
        )
        with AuthTestClient(self.app) as client:
            # At 4:1 the largest permitted request is 5760 by 1440.
            response = client.get("/front_door/latest.webp?height=1440")
            self.assertEqual(response.status_code, 200)
            image = cv2.imdecode(np.frombuffer(response.content, np.uint8), 1)
            self.assertEqual(image.shape[:2], frame.shape[:2])
            for height in (1441, 4096):
                with self.subTest(height=height):
                    response = client.get(f"/front_door/latest.webp?height={height}")
                    self.assertEqual(response.status_code, 422)

    def test_latest_frame_stale_falls_back_to_preview(self):
        camera = "front_door"
        dummy_frame = np.zeros((180, 320, 3), np.uint8)
        self.app.detected_frames_processor.get_current_frame_with_time.return_value = (
            dummy_frame,
            1000.0,
        )

        # 2. Create a dummy preview file
        preview_path = os.path.join(
            PREVIEW_CACHE_DIR, f"preview_{camera}-999.0.{PREVIEW_FRAME_TYPE}"
        )
        cv2.imwrite(preview_path, dummy_frame)

        with AuthTestClient(self.app) as client:
            response = client.get(f"/{camera}/latest.webp")
            assert response.status_code == 200
            assert response.headers.get("X-Frigate-Offline") == "true"

    def test_latest_frame_no_preview_found(self):
        camera = "front_door"
        self.app.detected_frames_processor.get_current_frame_with_time.return_value = (
            None,
            0.0,
        )
        self.app.camera_error_image = np.zeros((180, 320, 3), np.uint8)
        with AuthTestClient(self.app) as client:
            response = client.get(f"/{camera}/latest.webp")
            assert response.status_code == 200
            assert response.headers.get("X-Frigate-Offline") == "true"
            assert "X-HeisenCam-Frame-Time" not in response.headers
