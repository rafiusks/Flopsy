"""Tests for WebSocket generation endpoint."""

import pytest
from flopsy.server import GenerationCancelled


class TestGenerationCancelled:
    def test_is_exception(self):
        exc = GenerationCancelled()
        assert isinstance(exc, Exception)

    def test_can_be_raised_and_caught(self):
        with pytest.raises(GenerationCancelled):
            raise GenerationCancelled()

    def test_with_message(self):
        exc = GenerationCancelled("user cancelled")
        assert str(exc) == "user cancelled"


class TestWebSocketEndpoint:
    def test_websocket_accepts_connection_and_validates(self):
        """Smoke test: endpoint exists, accepts a WebSocket connection, and validates input.

        We send an invalid request (bad dimensions) to verify the endpoint is wired
        up and responds with validation errors. Full generation requires an initialized
        engine which is expensive to set up in unit tests.
        """
        from fastapi.testclient import TestClient
        from flopsy.server import app

        client = TestClient(app)
        with client.websocket_connect("/ws/generate") as ws:
            ws.send_json({
                "type": "generate",
                "model_id": "test",
                "prompt": "test prompt",
                "width": 64,  # invalid — too small
                "height": 512,
                "steps": 20,
            })
            response = ws.receive_json()
            assert response["type"] == "error"
            assert "128-2048" in response["message"]

    def test_websocket_rejects_invalid_dimensions(self):
        """Validation: dimensions outside 128-2048 are rejected."""
        from fastapi.testclient import TestClient
        from flopsy.server import app

        client = TestClient(app)
        with client.websocket_connect("/ws/generate") as ws:
            ws.send_json({
                "type": "generate",
                "model_id": "test",
                "prompt": "test",
                "width": 50,  # too small
                "height": 512,
                "steps": 20,
            })
            response = ws.receive_json()
            assert response["type"] == "error"
            assert "128-2048" in response["message"]

    def test_websocket_rejects_invalid_steps(self):
        """Validation: steps outside 1-150 are rejected."""
        from fastapi.testclient import TestClient
        from flopsy.server import app

        client = TestClient(app)
        with client.websocket_connect("/ws/generate") as ws:
            ws.send_json({
                "type": "generate",
                "model_id": "test",
                "prompt": "test",
                "width": 512,
                "height": 512,
                "steps": 200,  # too many
            })
            response = ws.receive_json()
            assert response["type"] == "error"
            assert "1-150" in response["message"]
