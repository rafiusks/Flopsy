"""Tests for WebSocket log stream handler."""

import asyncio
import logging
from unittest.mock import MagicMock

import pytest

from flopsy.log_stream import WebSocketLogHandler, format_module_name


class TestFormatModuleName:
    def test_strips_flopsy_prefix(self):
        assert format_module_name("flopsy.engine") == "engine"

    def test_strips_backend_prefix(self):
        assert format_module_name("flopsy.backend_diffusers") == "diffusers"

    def test_strips_both_prefixes(self):
        assert format_module_name("flopsy.backend_mlx") == "mlx"

    def test_root_flopsy_becomes_server(self):
        assert format_module_name("flopsy") == "server"

    def test_non_flopsy_module_unchanged(self):
        assert format_module_name("uvicorn.error") == "uvicorn.error"

    def test_face_restore_keeps_name(self):
        assert format_module_name("flopsy.face_restore") == "face_restore"

    def test_coreml(self):
        assert format_module_name("flopsy.backend_coreml") == "coreml"


class TestWebSocketLogHandler:
    def test_formats_log_record(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Loading model %s",
            args=("dreamshaper-8",),
            exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "INFO"
        assert line["module"] == "engine"
        assert line["message"] == "Loading model dreamshaper-8"
        assert "timestamp" in line

    def test_ring_buffer_max_size(self):
        handler = WebSocketLogHandler(buffer_size=3)
        for i in range(5):
            record = logging.LogRecord(
                name="flopsy", level=logging.INFO,
                pathname="", lineno=0, msg=f"msg {i}", args=(), exc_info=None,
            )
            handler.buffer.append(handler.format_line(record))
        assert len(handler.buffer) == 3
        assert handler.buffer[0]["message"] == "msg 2"

    def test_error_level_captured(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine", level=logging.ERROR,
            pathname="", lineno=0, msg="Generation failed", args=(), exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "ERROR"

    def test_warning_level_captured(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine", level=logging.WARNING,
            pathname="", lineno=0, msg="Low memory", args=(), exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "WARNING"
