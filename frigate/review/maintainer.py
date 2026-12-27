"""Maintain review segments in db."""

import datetime
import json
import logging
import os
import random
import string
import sys
import threading
from collections import deque
from multiprocessing.synchronize import Event as MpEvent
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from frigate.comms.detections_updater import DetectionSubscriber, DetectionTypeEnum
from frigate.comms.inter_process import InterProcessRequestor
from frigate.comms.review_updater import ReviewDataPublisher
from frigate.config import CameraConfig, FrigateConfig
from frigate.config.camera.updater import (
    CameraConfigUpdateEnum,
    CameraConfigUpdateSubscriber,
)
from frigate.const import (
    CLEAR_ONGOING_REVIEW_SEGMENTS,
    CLIPS_DIR,
    UPSERT_REVIEW_SEGMENT,
)
from frigate.models import ReviewSegment
from frigate.review.types import SeverityEnum
from frigate.track.object_processing import ManualEventState
from frigate.util.image import (
    SharedMemoryFrameManager,
    calculate_16_9_crop,
    write_image,
)

logger = logging.getLogger(__name__)


THUMB_HEIGHT = 180
THUMB_WIDTH = 320


class PendingReviewSegment:
    def __init__(
        self,
        camera: str,
        frame_time: float,
        severity: SeverityEnum,
        detections: dict[str, str],
        sub_labels: dict[str, str],
        zones: list[str],
        audio: set[str],
    ):
        rand_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
        self.id = f"{frame_time}-{rand_id}"
        self.camera = camera
        self.start_time = frame_time
        self.severity = severity
        self.detections = detections
        self.sub_labels = sub_labels
        self.zones = zones
        self.audio = audio
        self.thumb_time: float | None = None
        self.last_alert_time: float | None = None
        self.last_detection_time: float = frame_time
        # A later detection can still become part of this alert if it resumes.
        self.follow_ups: deque[PendingReviewSegment] = deque()

        if severity == SeverityEnum.alert:
            self.last_alert_time = frame_time

        # thumbnail
        self._frame: np.ndarray[Any, Any] = np.zeros(
            (THUMB_HEIGHT * 3 // 2, THUMB_WIDTH), np.uint8
        )
        self.has_frame = False
        self.frame_active_count = 0
        self.frame_path = os.path.join(
            CLIPS_DIR, f"review/thumb-{self.camera}-{self.id}.webp"
        )

    def update_frame(
        self,
        camera_config: CameraConfig,
        frame: np.ndarray,
        objects: list[dict[str, Any]],
        *,
        persist: bool = True,
    ) -> None:
        min_x = camera_config.frame_shape[1]
        min_y = camera_config.frame_shape[0]
        max_x = 0
        max_y = 0

        # find bounds for all boxes
        for o in objects:
            min_x = min(o["box"][0], min_x)
            min_y = min(o["box"][1], min_y)
            max_x = max(o["box"][2], max_x)
            max_y = max(o["box"][3], max_y)

        region = calculate_16_9_crop(
            camera_config.frame_shape, min_x, min_y, max_x, max_y
        )

        # could not find suitable 16:9 region
        if not region:
            return

        self.frame_active_count = len(objects)
        color_frame = cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_I420)
        color_frame = color_frame[region[1] : region[3], region[0] : region[2]]
        width = int(THUMB_HEIGHT * color_frame.shape[1] / color_frame.shape[0])
        self._frame = cv2.resize(
            color_frame, dsize=(width, THUMB_HEIGHT), interpolation=cv2.INTER_AREA
        )

        if self._frame is not None:
            self.thumb_time = datetime.datetime.now().timestamp()
            self.has_frame = True
            if persist:
                self.write_thumbnail()

    def write_thumbnail(self) -> None:
        """Save a selected review thumbnail only when it will be published."""
        if self.has_frame:
            Path(self.frame_path).parent.mkdir(parents=True, exist_ok=True)
            if not write_image(
                self.frame_path, self._frame, [int(cv2.IMWRITE_WEBP_QUALITY), 60]
            ):
                logger.error("Failed to write review thumbnail to %s", self.frame_path)

    def save_full_frame(self, camera_config: CameraConfig, frame: np.ndarray) -> None:
        color_frame = cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_I420)
        width = int(THUMB_HEIGHT * color_frame.shape[1] / color_frame.shape[0])
        self._frame = cv2.resize(
            color_frame, dsize=(width, THUMB_HEIGHT), interpolation=cv2.INTER_AREA
        )

        if self._frame is not None:
            self.has_frame = True
            Path(self.frame_path).parent.mkdir(parents=True, exist_ok=True)
            if not write_image(
                self.frame_path, self._frame, [int(cv2.IMWRITE_WEBP_QUALITY), 60]
            ):
                logger.error("Failed to write review thumbnail to %s", self.frame_path)

    def add_objects(self, objects: list[dict[str, Any]], attributes: list[str]) -> None:
        """Keep the same labels and zones on new, resumed and deferred reviews."""
        for obj in objects:
            key = obj["id"]
            sub_label = obj["sub_label"]
            if not sub_label:
                self.detections.setdefault(key, obj["label"])
            elif not sub_label[0] or sub_label[0] in attributes:
                self.detections[key] = sub_label[0] or obj["label"]
                self.sub_labels.pop(key, None)
            else:
                self.detections[key] = f"{obj['label']}-verified"
                self.sub_labels[key] = sub_label[0]

            for zone in obj["current_zones"]:
                if zone not in self.zones:
                    self.zones.append(zone)

    def merge_follow_ups(self) -> None:
        """Keep intervening objects if the alert resumed before its cutoff."""
        while self.follow_ups:
            follow_up = self.follow_ups[0]
            if (
                self.last_alert_time is None
                or follow_up.start_time > self.last_alert_time
            ):
                break

            self.follow_ups.popleft()
            self.detections.update(follow_up.detections)
            self.sub_labels.update(follow_up.sub_labels)
            for zone in follow_up.zones:
                if zone not in self.zones:
                    self.zones.append(zone)

    def get_data(self, ended: bool) -> dict:
        end_time = None

        if ended:
            if self.severity == SeverityEnum.alert:
                end_time = self.last_alert_time
            else:
                end_time = self.last_detection_time

        # Only zones would otherwise share a mutable list with the live segment.
        return {
            ReviewSegment.id.name: self.id,
            ReviewSegment.camera.name: self.camera,
            ReviewSegment.start_time.name: self.start_time,
            ReviewSegment.end_time.name: end_time,
            ReviewSegment.severity.name: self.severity.value,
            ReviewSegment.thumb_path.name: self.frame_path,
            ReviewSegment.data.name: {
                "detections": list(set(self.detections.keys())),
                "objects": list(set(self.detections.values())),
                "verified_objects": [
                    o for o in self.detections.values() if "-verified" in o
                ],
                "sub_labels": list(self.sub_labels.values()),
                "zones": self.zones.copy(),
                "audio": list(self.audio),
                "thumb_time": self.thumb_time,
                "metadata": None,
            },
        }


class ActiveObjects:
    def __init__(
        self,
        frame_time: float,
        camera_config: CameraConfig,
        all_objects: list[dict[str, Any]],
    ):
        self.camera_config = camera_config

        # get current categorization of objects to know if
        # these objects are currently being categorized
        self.categorized_objects: dict[str, list[dict[str, Any]]] = {
            "alerts": [],
            "detections": [],
        }

        for o in all_objects:
            if (
                o["motionless_count"] >= camera_config.detect.stationary.threshold
                and not o["pending_loitering"]
            ):
                # no stationary objects unless loitering
                continue

            if o["position_changes"] == 0:
                # object must have moved at least once
                continue

            if o["frame_time"] != frame_time:
                # object must be detected in this frame
                continue

            if o["false_positive"]:
                # object must not be a false positive
                continue

            if (
                o["label"] in camera_config.review.alerts.labels
                and (
                    not camera_config.review.alerts.required_zones
                    or (
                        len(o["current_zones"]) > 0
                        and set(o["current_zones"])
                        & set(camera_config.review.alerts.required_zones)
                    )
                )
                and camera_config.review.alerts.enabled
            ):
                self.categorized_objects["alerts"].append(o)
                continue

            if (
                (
                    camera_config.review.detections.labels is None
                    or o["label"] in camera_config.review.detections.labels
                )
                and (
                    not camera_config.review.detections.required_zones
                    or (
                        len(o["current_zones"]) > 0
                        and set(o["current_zones"])
                        & set(camera_config.review.detections.required_zones)
                    )
                )
                and camera_config.review.detections.enabled
            ):
                self.categorized_objects["detections"].append(o)
                continue

    def has_active_objects(self) -> bool:
        return (
            len(self.categorized_objects["alerts"]) > 0
            or len(self.categorized_objects["detections"]) > 0
        )

    def has_activity_category(self, severity: SeverityEnum) -> bool:
        if (
            severity == SeverityEnum.alert
            and len(self.categorized_objects["alerts"]) > 0
        ):
            return True

        if (
            severity == SeverityEnum.detection
            and len(self.categorized_objects["detections"]) > 0
        ):
            return True

        return False

    def get_all_objects(self) -> list[dict[str, Any]]:
        return (
            self.categorized_objects["alerts"] + self.categorized_objects["detections"]
        )


class ReviewSegmentMaintainer(threading.Thread):
    """Maintain review segments."""

    def __init__(self, config: FrigateConfig, stop_event: MpEvent):
        super().__init__(name="review_segment_maintainer")
        self.config = config
        self.active_review_segments: dict[str, PendingReviewSegment | None] = {}
        self.frame_manager = SharedMemoryFrameManager()

        # create communication for review segments
        self.requestor = InterProcessRequestor()
        self.config_subscriber = CameraConfigUpdateSubscriber(
            config,
            config.cameras,
            [
                CameraConfigUpdateEnum.add,
                CameraConfigUpdateEnum.enabled,
                CameraConfigUpdateEnum.record,
                CameraConfigUpdateEnum.remove,
                CameraConfigUpdateEnum.review,
            ],
        )
        self.detection_subscriber = DetectionSubscriber(DetectionTypeEnum.all.value)
        self.review_publisher = ReviewDataPublisher("")

        # manual events
        self.indefinite_events: dict[str, dict[str, Any]] = {}

        # ensure dirs
        Path(os.path.join(CLIPS_DIR, "review")).mkdir(exist_ok=True)

        self.stop_event = stop_event

        # clear ongoing review segments from last instance
        self.requestor.send_data(CLEAR_ONGOING_REVIEW_SEGMENTS, "")

    def _publish_segment_start(
        self,
        segment: PendingReviewSegment,
    ) -> None:
        """New segment."""
        new_data = segment.get_data(ended=False)
        self.requestor.send_data(UPSERT_REVIEW_SEGMENT, new_data)
        start_data = {k: v for k, v in new_data.items()}
        review_update = {
            "type": "new",
            "before": start_data,
            "after": start_data,
        }
        self.requestor.send_data(
            "reviews",
            json.dumps(review_update),
        )
        self.review_publisher.publish(review_update, segment.camera)  # type: ignore[arg-type]
        self.requestor.send_data(
            f"{segment.camera}/review_status", segment.severity.value.upper()
        )

    def _publish_segment_update(
        self,
        segment: PendingReviewSegment,
        camera_config: CameraConfig,
        frame: np.ndarray | None,
        objects: list[dict[str, Any]],
        prev_data: dict[str, Any],
    ) -> None:
        """Update segment."""
        if frame is not None:
            segment.update_frame(camera_config, frame, objects)

        new_data = segment.get_data(ended=False)
        self.requestor.send_data(UPSERT_REVIEW_SEGMENT, new_data)
        review_update = {
            "type": "update",
            "before": {k: v for k, v in prev_data.items()},
            "after": {k: v for k, v in new_data.items()},
        }
        self.requestor.send_data(
            "reviews",
            json.dumps(review_update),
        )
        self.review_publisher.publish(review_update, segment.camera)  # type: ignore[arg-type]
        self.requestor.send_data(
            f"{segment.camera}/review_status", segment.severity.value.upper()
        )

    def _publish_segment_end(
        self,
        segment: PendingReviewSegment,
        prev_data: dict[str, Any],
    ) -> float | None:
        """End segment."""
        final_data = segment.get_data(ended=True)
        end_time: float | None = final_data[ReviewSegment.end_time.name]
        self.requestor.send_data(UPSERT_REVIEW_SEGMENT, final_data)
        review_update = {
            "type": "end",
            "before": {k: v for k, v in prev_data.items()},
            "after": {k: v for k, v in final_data.items()},
        }
        self.requestor.send_data(
            "reviews",
            json.dumps(review_update),
        )
        self.review_publisher.publish(review_update, segment.camera)  # type: ignore[arg-type]
        self.requestor.send_data(f"{segment.camera}/review_status", "NONE")
        self.active_review_segments[segment.camera] = None
        return end_time

    def forcibly_end_segment(self, camera: str) -> float | None:
        """Forcibly end the pending segment for a camera."""
        segment = self.active_review_segments.get(camera)
        if segment:
            if self.indefinite_events.get(camera):
                self.indefinite_events[camera] = {}
                now = datetime.datetime.now().timestamp()

                if segment.last_alert_time == sys.maxsize:
                    segment.last_alert_time = now

                if segment.last_detection_time == sys.maxsize:
                    segment.last_detection_time = now

            return self._finish_segment(segment, segment.get_data(False))
        return None

    def _finish_segment(
        self,
        segment: PendingReviewSegment,
        prev_data: dict[str, Any],
        frame_time: float | None = None,
    ) -> float | None:
        """Close the item before publishing any disjoint detections in time order."""
        segment.merge_follow_ups()
        end_time = self._publish_segment_end(segment, prev_data)
        for detection in segment.follow_ups:
            if detection.has_frame:
                detection.write_thumbnail()
            self.active_review_segments[segment.camera] = detection
            self._publish_segment_start(detection)
            if frame_time is not None and detection is segment.follow_ups[-1]:
                review = self.config.cameras[segment.camera].review
                if (
                    frame_time
                    <= detection.last_detection_time + review.detections.cutoff_time
                ):
                    break
            end_time = self._publish_segment_end(detection, detection.get_data(False))
        segment.follow_ups.clear()
        return end_time

    def get_manual_event_severity(self, camera: str, label: str) -> SeverityEnum | None:
        """Determine the review severity for a manual event label.

        Alert labels take precedence over detection labels, matching how
        tracked objects are categorized. Labels in neither list default to
        alerts so manual events keep their historical severity.
        """
        review_config = self.config.cameras[camera].review
        # label contains 'label: sub_label', only the label is categorized
        label = label.split(": ")[0]

        if review_config.alerts.enabled and label in review_config.alerts.labels:
            return SeverityEnum.alert

        if (
            review_config.detections.enabled
            and review_config.detections.labels is not None
            and label in review_config.detections.labels
        ):
            return SeverityEnum.detection

        if review_config.alerts.enabled:
            return SeverityEnum.alert

        return None

    def _defer_detections(
        self,
        segment: PendingReviewSegment,
        frame_name: str,
        frame_time: float,
        objects: list[dict[str, Any]],
    ) -> None:
        """Retain the observations while waiting for the alert cutoff."""
        camera = self.config.cameras[segment.camera]
        previous = segment.follow_ups[-1] if segment.follow_ups else None
        if previous is None or (
            frame_time
            > previous.last_detection_time + camera.review.detections.cutoff_time
            and not any(obj["id"] in previous.detections for obj in objects)
        ):
            segment.follow_ups.append(
                PendingReviewSegment(
                    segment.camera,
                    frame_time,
                    SeverityEnum.detection,
                    {},
                    {},
                    [],
                    set(),
                )
            )

        follow_up = segment.follow_ups[-1]
        follow_up.last_detection_time = max(follow_up.last_detection_time, frame_time)
        follow_up.add_objects(objects, self.config.model.all_attributes)
        if len(objects) <= follow_up.frame_active_count:
            return

        try:
            frame = self.frame_manager.get(frame_name, camera.frame_shape_yuv)
            if frame is not None:
                try:
                    # Keep just the cropped thumbnail. A resumed alert needs no new file.
                    follow_up.update_frame(camera, frame, objects, persist=False)
                finally:
                    self.frame_manager.close(frame_name)
        except FileNotFoundError:
            return

    def update_existing_segment(
        self,
        segment: PendingReviewSegment,
        frame_name: str,
        frame_time: float,
        objects: list[dict[str, Any]],
    ) -> None:
        """Update a review and resolve activity after its last alert frame."""
        camera_config = self.config.cameras[segment.camera]
        activity = ActiveObjects(frame_time, camera_config, objects)
        prev_data = segment.get_data(False)
        # Audio or manual activity can resume the alert between video frames.
        if segment.follow_ups:
            segment.merge_follow_ups()
        alert_time = segment.last_alert_time
        alert_active = activity.has_activity_category(SeverityEnum.alert)
        alert_expired = (
            segment.severity == SeverityEnum.alert
            and alert_time is not None
            and frame_time > alert_time + camera_config.review.alerts.cutoff_time
            and (not alert_active or bool(segment.follow_ups))
        )
        detection_expired = (
            segment.severity == SeverityEnum.detection
            and not activity.has_active_objects()
            and frame_time
            > segment.last_detection_time + camera_config.review.detections.cutoff_time
        )
        if alert_expired or detection_expired:
            self._finish_segment(segment, prev_data, frame_time)
            remaining = self.active_review_segments.get(segment.camera)
            if remaining is None:
                if activity.has_active_objects():
                    self.check_if_new_segment(
                        segment.camera, frame_name, frame_time, objects
                    )
                return
            segment = remaining
            prev_data = segment.get_data(False)

        if not activity.has_active_objects():
            if not segment.has_frame:
                try:
                    yuv_frame = self.frame_manager.get(
                        frame_name, camera_config.frame_shape_yuv
                    )
                    if yuv_frame is None:
                        return
                    segment.save_full_frame(camera_config, yuv_frame)
                    self.frame_manager.close(frame_name)
                    self._publish_segment_update(
                        segment, camera_config, None, [], prev_data
                    )
                except FileNotFoundError:
                    return
            return

        active = activity.get_all_objects()
        upgrade = False
        if alert_active:
            if segment.last_alert_time is None or frame_time > segment.last_alert_time:
                segment.last_alert_time = frame_time
            upgrade = segment.severity != SeverityEnum.alert
            segment.severity = SeverityEnum.alert
            segment.merge_follow_ups()
        elif segment.severity == SeverityEnum.alert and alert_time is not None:
            later = [obj for obj in active if obj["start_time"] > alert_time]
            if later:
                self._defer_detections(segment, frame_name, frame_time, later)
                active = [obj for obj in active if obj["start_time"] <= alert_time]
                if not active:
                    return

        if activity.has_activity_category(SeverityEnum.detection):
            segment.last_detection_time = max(segment.last_detection_time, frame_time)
        segment.add_objects(active, self.config.model.all_attributes)
        update_image = upgrade or len(active) > segment.frame_active_count
        if (
            update_image
            or len(prev_data["data"]["detections"]) != len(segment.detections)
            or prev_data["data"]["sub_labels"] != list(segment.sub_labels.values())
        ):
            if not update_image:
                self._publish_segment_update(
                    segment, camera_config, None, active, prev_data
                )
                return
            try:
                yuv_frame = self.frame_manager.get(
                    frame_name, camera_config.frame_shape_yuv
                )
                if yuv_frame is not None:
                    self._publish_segment_update(
                        segment, camera_config, yuv_frame, active, prev_data
                    )
                    self.frame_manager.close(frame_name)
            except FileNotFoundError:
                return

    def check_if_new_segment(
        self,
        camera: str,
        frame_name: str,
        frame_time: float,
        objects: list[dict[str, Any]],
    ) -> None:
        """Check if a new review segment should be created."""
        camera_config = self.config.cameras[camera]
        activity = ActiveObjects(frame_time, camera_config, objects)

        if not activity.has_active_objects():
            return

        severity = (
            SeverityEnum.alert
            if activity.has_activity_category(SeverityEnum.alert)
            else SeverityEnum.detection
        )
        new_segment = PendingReviewSegment(
            camera, frame_time, severity, {}, {}, [], set()
        )
        active = activity.get_all_objects()
        new_segment.add_objects(active, self.config.model.all_attributes)
        self.active_review_segments[camera] = new_segment

        try:
            yuv_frame = self.frame_manager.get(
                frame_name, camera_config.frame_shape_yuv
            )
            if yuv_frame is None:
                logger.debug(f"Failed to get frame {frame_name} from SHM")
                return

            new_segment.update_frame(camera_config, yuv_frame, active)
            self.frame_manager.close(frame_name)
            self._publish_segment_start(new_segment)
        except FileNotFoundError:
            return

    def run(self) -> None:
        while not self.stop_event.is_set():
            # check if there is an updated config
            updated_topics = self.config_subscriber.check_for_updates()

            if "record" in updated_topics:
                for camera in updated_topics["record"]:
                    self.forcibly_end_segment(camera)

            if "enabled" in updated_topics:
                for camera in updated_topics["enabled"]:
                    self.forcibly_end_segment(camera)

            result = self.detection_subscriber.check_for_update(timeout=1)

            if not result:
                continue

            topic, data = result

            if not topic or not data:
                continue

            if topic == DetectionTypeEnum.video.value:
                (
                    camera,
                    frame_name,
                    frame_time,
                    current_tracked_objects,
                    _,
                    _,
                ) = data
            elif topic == DetectionTypeEnum.audio.value:
                (
                    camera,
                    frame_time,
                    _,
                    audio_detections,
                ) = data
            elif (
                topic == DetectionTypeEnum.api.value
                or topic == DetectionTypeEnum.lpr.value
            ):
                (
                    camera,
                    frame_time,
                    manual_info,
                ) = data

                if camera not in self.indefinite_events:
                    self.indefinite_events[camera] = {}

            if camera not in self.config.cameras:
                continue

            if (
                not self.config.cameras[camera].enabled
                or not self.config.cameras[camera].record.enabled
            ):
                continue

            current_segment = self.active_review_segments.get(camera)

            # Check if the current segment should be processed based on enabled settings
            if current_segment:
                if (
                    current_segment.severity == SeverityEnum.alert
                    and not self.config.cameras[camera].review.alerts.enabled
                ) or (
                    current_segment.severity == SeverityEnum.detection
                    and not self.config.cameras[camera].review.detections.enabled
                ):
                    self.forcibly_end_segment(camera)
                    continue

            # If we reach here, the segment can be processed (if it exists)
            if current_segment is not None:
                if topic == DetectionTypeEnum.video:
                    self.update_existing_segment(
                        current_segment,
                        frame_name,
                        frame_time,
                        current_tracked_objects,
                    )
                elif topic == DetectionTypeEnum.audio and len(audio_detections) > 0:
                    camera_config = self.config.cameras[camera]

                    for audio in audio_detections:
                        if (
                            audio in camera_config.review.alerts.labels
                            and camera_config.review.alerts.enabled
                        ):
                            current_segment.audio.add(audio)
                            current_segment.severity = SeverityEnum.alert
                            current_segment.last_alert_time = frame_time
                        elif (
                            camera_config.review.detections.labels is None
                            or audio in camera_config.review.detections.labels
                        ) and camera_config.review.detections.enabled:
                            current_segment.audio.add(audio)
                            current_segment.last_detection_time = frame_time
                elif topic == DetectionTypeEnum.api or topic == DetectionTypeEnum.lpr:
                    if manual_info["state"] == ManualEventState.complete:
                        current_segment.detections[manual_info["event_id"]] = (
                            manual_info["label"]
                        )
                        if topic == DetectionTypeEnum.api:
                            severity = self.get_manual_event_severity(
                                camera, manual_info["label"]
                            )

                            if severity == SeverityEnum.alert:
                                current_segment.severity = SeverityEnum.alert
                                current_segment.last_alert_time = manual_info[
                                    "end_time"
                                ]
                            elif severity == SeverityEnum.detection:
                                current_segment.last_detection_time = manual_info[
                                    "end_time"
                                ]
                        elif (
                            topic == DetectionTypeEnum.lpr
                            and self.config.cameras[camera].review.detections.enabled
                        ):
                            current_segment.severity = SeverityEnum.detection
                            current_segment.last_alert_time = manual_info["end_time"]
                    elif manual_info["state"] == ManualEventState.start:
                        self.indefinite_events[camera][manual_info["event_id"]] = (
                            manual_info["label"]
                        )
                        current_segment.detections[manual_info["event_id"]] = (
                            manual_info["label"]
                        )
                        if topic == DetectionTypeEnum.api:
                            if (
                                self.get_manual_event_severity(
                                    camera, manual_info["label"]
                                )
                                == SeverityEnum.alert
                            ):
                                current_segment.severity = SeverityEnum.alert
                        elif (
                            topic == DetectionTypeEnum.lpr
                            and self.config.cameras[camera].review.detections.enabled
                        ):
                            current_segment.severity = SeverityEnum.detection

                        # temporarily make it so this event can not end
                        current_segment.last_alert_time = sys.maxsize
                        current_segment.last_detection_time = sys.maxsize
                    elif manual_info["state"] == ManualEventState.end:
                        event_id = manual_info["event_id"]

                        if event_id in self.indefinite_events[camera]:
                            self.indefinite_events[camera].pop(event_id)

                            if len(self.indefinite_events[camera]) == 0:
                                current_segment.last_alert_time = manual_info[
                                    "end_time"
                                ]
                                current_segment.last_detection_time = manual_info[
                                    "end_time"
                                ]
                        else:
                            logger.error(
                                f"Event with ID {event_id} has a set duration and can not be ended manually."
                            )
            else:
                if topic == DetectionTypeEnum.video:
                    if (
                        self.config.cameras[camera].review.alerts.enabled
                        or self.config.cameras[camera].review.detections.enabled
                    ):
                        self.check_if_new_segment(
                            camera,
                            frame_name,
                            frame_time,
                            current_tracked_objects,
                        )
                elif topic == DetectionTypeEnum.audio and len(audio_detections) > 0:
                    severity = None

                    camera_config = self.config.cameras[camera]
                    detections = set()

                    for audio in audio_detections:
                        if (
                            audio in camera_config.review.alerts.labels
                            and camera_config.review.alerts.enabled
                        ):
                            detections.add(audio)
                            severity = SeverityEnum.alert
                        elif (
                            camera_config.review.detections.labels is None
                            or audio in camera_config.review.detections.labels
                        ) and camera_config.review.detections.enabled:
                            detections.add(audio)

                            if not severity:
                                severity = SeverityEnum.detection

                    if severity:
                        self.active_review_segments[camera] = PendingReviewSegment(
                            camera,
                            frame_time,
                            severity,
                            {},
                            {},
                            [],
                            detections,
                        )
                elif topic == DetectionTypeEnum.api:
                    severity = self.get_manual_event_severity(
                        camera, manual_info["label"]
                    )

                    if severity:
                        api_segment = PendingReviewSegment(
                            camera,
                            frame_time,
                            severity,
                            {manual_info["event_id"]: manual_info["label"]},
                            {},
                            [],
                            set(),
                        )
                        self.active_review_segments[camera] = api_segment

                        if manual_info["state"] == ManualEventState.start:
                            self.indefinite_events[camera][manual_info["event_id"]] = (
                                manual_info["label"]
                            )
                            # temporarily make it so this event can not end
                            api_segment.last_alert_time = sys.maxsize
                            api_segment.last_detection_time = sys.maxsize
                        elif manual_info["state"] == ManualEventState.complete:
                            api_segment.last_alert_time = manual_info["end_time"]
                            api_segment.last_detection_time = manual_info["end_time"]
                    else:
                        logger.warning(
                            f"Manual event API has been called for {camera}, but alerts and detections are disabled. This manual event will not appear as an alert or detection."
                        )
                elif topic == DetectionTypeEnum.lpr:
                    if self.config.cameras[camera].review.detections.enabled:
                        lpr_segment = PendingReviewSegment(
                            camera,
                            frame_time,
                            SeverityEnum.detection,
                            {manual_info["event_id"]: manual_info["label"]},
                            {},
                            [],
                            set(),
                        )
                        self.active_review_segments[camera] = lpr_segment

                        if manual_info["state"] == ManualEventState.start:
                            self.indefinite_events[camera][manual_info["event_id"]] = (
                                manual_info["label"]
                            )
                            # temporarily make it so this event can not end
                            lpr_segment.last_alert_time = sys.maxsize
                            lpr_segment.last_detection_time = sys.maxsize
                        elif manual_info["state"] == ManualEventState.complete:
                            lpr_segment.last_alert_time = manual_info["end_time"]
                            lpr_segment.last_detection_time = manual_info["end_time"]
                    else:
                        logger.warning(
                            f"Dedicated LPR camera API has been called for {camera}, but detections are disabled. LPR events will not appear as a detection."
                        )

        self.config_subscriber.stop()
        self.requestor.stop()
        self.detection_subscriber.stop()
        logger.info("Exiting review maintainer...")
