"""Contract checks for the chat stream with a mocked provider and tools."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from frigate.api.chat import chat_completion
from frigate.api.defs.request.chat_body import ChatCompletionRequest


class TestChatStream(unittest.IsolatedAsyncioTestCase):
    async def test_repeated_provider_ids_and_iteration_limit(self):
        async def stream(**kwargs):
            yield (
                "message",
                {
                    "tool_calls": [
                        {"id": "call_0", "name": "search_objects", "arguments": {}}
                    ]
                },
            )

        async def execute(calls, request, allowed_cameras):
            return (
                [],
                [{"role": "tool", "tool_call_id": calls[0]["id"], "content": "[]"}],
                [],
            )

        request = MagicMock()
        request.app.genai_manager.chat_client = SimpleNamespace(
            chat_with_tools_stream=stream
        )
        request.is_disconnected = AsyncMock(return_value=False)
        body = ChatCompletionRequest(
            messages=[
                {"role": "system", "content": "mock"},
                {"role": "user", "content": "Find people"},
            ],
            stream=True,
            max_tool_iterations=2,
        )
        with (
            patch("frigate.api.chat.get_attribute_classifications", return_value={}),
            patch("frigate.api.chat.get_tool_definitions", return_value=[]),
            patch("frigate.api.chat._execute_pending_tools", side_effect=execute),
        ):
            response = await chat_completion(request, body, [])
            events = [json.loads(chunk) async for chunk in response.body_iterator]

        self.assertEqual(
            [event["type"] for event in events],
            ["messages", "messages", "error", "done"],
        )
        chain = events[1]["messages"]
        first_id = chain[2]["tool_calls"][0]["id"]
        second_id = chain[4]["tool_calls"][0]["id"]
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(chain[3]["tool_call_id"], first_id)
        self.assertEqual(chain[5]["tool_call_id"], second_id)
        self.assertIn("maximum number", events[2]["error"])
