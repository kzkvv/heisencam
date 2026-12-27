import unittest
from unittest.mock import Mock, patch

import numpy as np
from pydantic import TypeAdapter, parse_obj_as

import frigate.detectors as detectors
import frigate.object_detection.base
from frigate.config import DetectorConfig, ModelConfig
from frigate.detectors import DetectorTypeEnum
from frigate.detectors.detector_config import InputTensorEnum


class TestLocalObjectDetector(unittest.TestCase):
    def test_localdetectorprocess_should_only_create_specified_detector_type(self):
        for det_type in detectors.api_types:
            with self.subTest(det_type=det_type):
                with patch.dict(
                    "frigate.detectors.api_types",
                    {det_type: Mock() for det_type in DetectorTypeEnum},
                ):
                    test_cfg = parse_obj_as(
                        DetectorConfig, ({"type": det_type, "model": {}})
                    )
                    test_cfg.model.path = "/test/modelpath"
                    test_obj = frigate.object_detection.base.LocalObjectDetector(
                        detector_config=test_cfg
                    )

                    assert test_obj is not None
                    for api_key, mock_detector in detectors.api_types.items():
                        if test_cfg.type == api_key:
                            mock_detector.assert_called_once_with(test_cfg)
                        else:
                            mock_detector.assert_not_called()

    @patch.dict(
        "frigate.detectors.api_types",
        {det_type: Mock() for det_type in DetectorTypeEnum},
    )
    def test_detect_raw_given_tensor_input_should_return_api_detect_raw_result(self):
        mock_cputfl = detectors.api_types[DetectorTypeEnum.cpu]

        TEST_DATA = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]
        TEST_DETECT_RESULT = np.ndarray([1, 2, 4, 8, 16, 32])
        test_obj_detect = frigate.object_detection.base.LocalObjectDetector(
            detector_config=parse_obj_as(DetectorConfig, {"type": "cpu", "model": {}})
        )

        mock_det_api = mock_cputfl.return_value
        mock_det_api.detect_raw.return_value = TEST_DETECT_RESULT

        test_result = test_obj_detect.detect_raw(TEST_DATA)

        mock_det_api.detect_raw.assert_called_once_with(tensor_input=TEST_DATA)
        assert test_result is mock_det_api.detect_raw.return_value

    @patch.dict(
        "frigate.detectors.api_types",
        {det_type: Mock() for det_type in DetectorTypeEnum},
    )
    def test_detect_raw_given_tensor_input_should_call_api_detect_raw_with_transposed_tensor(
        self,
    ):
        mock_cputfl = detectors.api_types[DetectorTypeEnum.cpu]

        TEST_DATA = np.zeros((1, 32, 32, 3), np.uint8)
        TEST_DETECT_RESULT = np.ndarray([1, 2, 4, 8, 16, 32])

        test_cfg = parse_obj_as(DetectorConfig, {"type": "cpu", "model": {}})
        test_cfg.model.input_tensor = InputTensorEnum.nchw

        test_obj_detect = frigate.object_detection.base.LocalObjectDetector(
            detector_config=test_cfg
        )

        mock_det_api = mock_cputfl.return_value
        mock_det_api.detect_raw.return_value = TEST_DETECT_RESULT

        test_result = test_obj_detect.detect_raw(TEST_DATA)

        mock_det_api.detect_raw.assert_called_once()
        assert (
            mock_det_api.detect_raw.call_args.kwargs["tensor_input"].shape
            == np.zeros((1, 3, 32, 32)).shape
        )

        assert test_result is mock_det_api.detect_raw.return_value

    @patch.dict(
        "frigate.detectors.api_types",
        {det_type: Mock() for det_type in DetectorTypeEnum},
    )
    @patch("frigate.object_detection.base.load_labels")
    def test_detect_given_tensor_input_should_return_lfiltered_detections(
        self, mock_load_labels
    ):
        mock_cputfl = detectors.api_types[DetectorTypeEnum.cpu]

        TEST_DATA = np.zeros((1, 32, 32, 3), np.uint8)
        TEST_DETECT_RAW = [
            [2, 0.9, 5, 4, 3, 2],
            [1, 0.5, 8, 7, 6, 5],
            [0, 0.4, 2, 4, 8, 16],
        ]
        TEST_DETECT_RESULT = [
            ("label-3", 0.9, (5, 4, 3, 2)),
            ("label-2", 0.5, (8, 7, 6, 5)),
        ]
        TEST_LABEL_FILE = "/test_labels.txt"
        mock_load_labels.return_value = [
            "label-1",
            "label-2",
            "label-3",
            "label-4",
            "label-5",
        ]

        test_cfg = parse_obj_as(DetectorConfig, {"type": "cpu", "model": {}})
        test_cfg.model = ModelConfig()
        test_obj_detect = frigate.object_detection.base.LocalObjectDetector(
            detector_config=test_cfg,
            labels=TEST_LABEL_FILE,
        )

        mock_load_labels.assert_called_once_with(TEST_LABEL_FILE)

        mock_det_api = mock_cputfl.return_value
        mock_det_api.detect_raw.return_value = TEST_DETECT_RAW

        test_result = test_obj_detect.detect(tensor_input=TEST_DATA, threshold=0.5)

        mock_det_api.detect_raw.assert_called_once()
        assert (
            mock_det_api.detect_raw.call_args.kwargs["tensor_input"].shape
            == np.zeros((1, 32, 32, 3)).shape
        )
        assert test_result == TEST_DETECT_RESULT


@unittest.skipUnless("openvino" in detectors.api_types, "OpenVINO is unavailable")
class TestOpenVinoSSD(unittest.TestCase):
    @patch("frigate.detectors.plugins.openvino.OpenVINOModelRunner")
    def setUp(self, runner: Mock) -> None:
        self.runner = runner.return_value
        self.runner.compiled_model.inputs = [Mock()]
        self.runner.compiled_model.outputs = [Mock()]
        self.runner.compiled_model.outputs[0].get_shape.return_value = (1, 1, 100, 7)
        self.runner.get_input_names.return_value = ["image"]
        config = TypeAdapter(DetectorConfig).validate_python(
            {"type": "openvino", "device": "CPU", "model": {"model_type": "ssd"}}
        )
        self.detector = frigate.object_detection.base.LocalObjectDetector(config)
        self.detector.labels = {0: "background", 1: "bird", 2: "dog", 3: "cat"}
        self.image = np.zeros((1, 320, 320, 3), dtype=np.uint8)

    def test_low_scoring_class_cannot_hide_a_later_detection(self) -> None:
        # SSD groups proposals by class. A weak bird can precede a strong dog.
        rows = np.array(
            [
                [0, 1, 0.32, 0.1, 0.2, 0.6, 0.9],
                [0, 2, 0.71, 0.15, 0.25, 0.75, 0.95],
                [0, 3, 0.85, 0.2, 0.1, 0.9, 0.7],
                [-1, 0, 0, 0, 0, 0, 0],
                [0, 1, 0.99, 0.1, 0.2, 0.6, 0.9],
            ],
            dtype=np.float32,
        )
        self.runner.run.return_value = [rows[None, None]]
        detections = self.detector.detect(self.image)
        self.assertEqual([d[0] for d in detections], ["cat", "dog"])
        np.testing.assert_allclose(detections[1][2], [0.25, 0.15, 0.95, 0.75])
        raw = self.detector.detect_raw(self.image)
        self.assertEqual(raw.shape, (20, 6))
        self.assertEqual(raw.dtype, np.float32)
        np.testing.assert_allclose(raw[:3, 1], [0.85, 0.71, 0.32])
        self.assertFalse(raw[3:].any())

    def test_empty_or_invalid_ssd_rows_leave_the_buffer_empty(self) -> None:
        rows = np.array(
            [
                [0, 1, np.nan, 0.1, 0.2, 0.6, 0.9],
                [0, 2, 0.8, 0.1, np.inf, 0.6, 0.9],
                [0, -1, 0.9, 0.1, 0.2, 0.6, 0.9],
                [-1, 0, 0, 0, 0, 0, 0],
            ],
            dtype=np.float32,
        )
        for detections in (rows, rows[-1:], rows[:0]):
            with self.subTest(length=len(detections)):
                self.runner.run.return_value = [detections[None, None]]
                self.assertFalse(self.detector.detect_raw(self.image).any())

    def test_top_results_are_selected_before_truncation(self) -> None:
        rows = np.zeros((1, 1, 22, 7), dtype=np.float32)
        rows[0, 0, :, 1] = 1
        rows[0, 0, :, 2] = 0.45
        rows[0, 0, 20:, 1:3] = [[2, 0.9], [3, 0.9]]
        self.runner.run.return_value = [rows]

        detections = self.detector.detect(self.image, threshold=0.4)
        self.assertEqual([d[0] for d in detections], ["dog", "cat"] + ["bird"] * 18)
