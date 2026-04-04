"""Tests for hardware detection."""

from unittest.mock import patch, MagicMock
import sys
from flopsy.hardware import detect_mps


class TestDetectMps:
    @patch("flopsy.hardware.platform")
    @patch("flopsy.hardware.psutil")
    def test_reports_full_system_ram_not_75_percent(self, mock_psutil, mock_platform):
        """Apple Silicon unified memory: GPU can access ALL system memory."""
        mock_psutil.virtual_memory.return_value = MagicMock(
            total=18 * 1024 * 1024 * 1024  # 18 GB
        )
        mock_platform.processor.return_value = "arm"

        # Mock torch before it's imported in detect_mps
        mock_torch = MagicMock()
        mock_torch.backends.mps.is_available.return_value = True

        with patch.dict(sys.modules, {"torch": mock_torch}):
            gpus = detect_mps()

        assert len(gpus) == 1
        assert gpus[0].vram_mb == 18432  # Full 18 GB, not 13824 (75%)
