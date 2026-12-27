"""HTTP regressions for event metadata, aggregate counts and search results."""

import json
from datetime import datetime
from typing import Any
from unittest.mock import Mock

from frigate.comms.event_metadata_updater import (
    EventMetadataPublisher,
    EventMetadataTypeEnum,
)
from frigate.models import Event, Recordings, ReviewSegment, Timeline
from frigate.test.http_api.base_http_test import AuthTestClient, BaseTestHttp


class TestHttpEventMetadata(BaseTestHttp):
    def setUp(self):
        super().setUp([Event, Recordings, ReviewSegment, Timeline])
        self.app = super().create_app()

    def test_summary_groups_events_with_different_scores(self):
        stamp = 1_767_268_800
        with AuthTestClient(self.app) as client:
            for event_id, score in (("low", 0.6), ("high", 0.9)):
                super().insert_mock_event(
                    event_id, start_time=stamp, data={"score": score}
                )
            response = client.get("/events/summary", params={"timezone": "UTC"})
            assert response.status_code == 200
            rows = response.json()
            assert [row["count"] for row in rows] == [2]
            assert "data" not in rows[0]

    def test_summary_counts_fall_back_transition_once(self):
        transition = datetime.fromisoformat("2026-11-01T06:00:00+00:00").timestamp()
        with AuthTestClient(self.app) as client:
            for event_id, stamp in (
                ("anchor", transition - 86400),
                ("before", transition - 1),
                ("at", transition),
                ("after", transition + 1),
            ):
                super().insert_mock_event(event_id, start_time=stamp)
            response = client.get(
                "/events/summary", params={"timezone": "America/New_York"}
            )
            assert response.status_code == 200
            assert [(row["day"], row["count"]) for row in response.json()] == [
                ("2026-10-31", 1),
                ("2026-11-01", 3),
            ]

    def test_semantic_search_deduplicates_overlapping_reviews(self):
        stamp = 1_767_268_800
        event_id = "overlap"
        self.app.frigate_config.semantic_search.enabled = True
        self.app.embeddings = Mock()
        self.app.embeddings.search_thumbnail.return_value = [(event_id, 0.05)]
        with AuthTestClient(self.app) as client:
            super().insert_mock_event(event_id, start_time=stamp)
            for i in range(2):
                ReviewSegment.create(
                    id=f"review-{i}",
                    camera="front_door",
                    start_time=stamp - i,
                    end_time=stamp + 10,
                    severity="alert",
                    thumb_path=f"/review-{i}.jpg",
                    data={"detections": [event_id]},
                )
            response = client.get(
                "/events/search",
                params={"search_type": "similarity", "event_id": event_id},
            )
            assert response.status_code == 200
            assert [row["id"] for row in response.json()] == [event_id]

    def _create_event(self, body: dict[str, Any]) -> tuple[Any, Mock]:
        publisher = Mock(spec=EventMetadataPublisher)
        app = super().create_app(event_metadata_publisher=publisher)

        with AuthTestClient(app) as client:
            response = client.post(
                "/events/front_door/package/create",
                json=body,
                headers={"remote-role": "admin"},
            )

        return response, publisher

    def test_create_event_with_path_data(self):
        path_data = [[[0.25, 0.1], 1000.0], [[0.5, 1.0], 1000.5]]
        response, publisher = self._create_event({"path_data": path_data})

        assert response.status_code == 200
        payload, topic = publisher.publish.call_args.args
        assert topic == EventMetadataTypeEnum.manual_event_create.value
        # the payload is sent to the object processor as JSON
        assert json.loads(json.dumps(payload))[-1] == path_data

    def test_create_event_without_path_data(self):
        response, publisher = self._create_event({})

        assert response.status_code == 200
        assert publisher.publish.call_args.args[0][-1] is None

    def test_create_event_rejects_invalid_path_data(self):
        invalid = {
            "pixel coordinates": [[[640, 360], 1000.0]],
            "negative coordinate": [[[-0.1, 0.5], 1000.0]],
            "missing timestamp": [[[0.5, 0.5]]],
            "missing y": [[[0.5], 1000.0]],
            "negative timestamp": [[[0.5, 0.5], -1]],
            "too many points": [[[0.5, 0.5], 1000.0]] * 1001,
        }

        for name, path_data in invalid.items():
            with self.subTest(name):
                response, publisher = self._create_event({"path_data": path_data})
                assert response.status_code == 422
                publisher.publish.assert_not_called()

    def test_get_event_list_filter_sub_labels(self):
        sub_labels = {
            "1.cyrillic": "Кузнецова Ира",
            "2.joined": "Ира, Bob",
            "3.ascii": "Alice",
            "4.none": None,
        }
        mock_embeddings = Mock()
        mock_embeddings.search_thumbnail.return_value = [(id, 0.1) for id in sub_labels]

        self.app.frigate_config.semantic_search.enabled = True
        self.app.embeddings = mock_embeddings

        with AuthTestClient(self.app) as client:
            for id, sub_label in sub_labels.items():
                super().insert_mock_event(id)
                Event.update(sub_label=sub_label).where(Event.id == id).execute()

            search_params = {"search_type": "similarity", "event_id": "1.cyrillic"}

            for path, params in (("/events", {}), ("/events/search", search_params)):

                def ids(query: str) -> set[str]:
                    events = client.get(
                        path, params={**params, "sub_labels": query}
                    ).json()
                    return {event["id"] for event in events}

                assert ids("Кузнецова Ира") == {"1.cyrillic"}
                assert ids("Ира") == {"2.joined"}
                assert ids("bob") == {"2.joined"}
                assert ids("ALICE") == {"3.ascii"}
                assert ids("None") == {"4.none"}
