"""Shared test fixtures for Flopsy backend tests."""

import pytest
from unittest.mock import MagicMock, patch
from flopsy.hardware import SystemProfile, GPUInfo, Accelerator


@pytest.fixture
def mps_profile():
    """Apple Silicon hardware profile (18 GB unified memory)."""
    return SystemProfile(
        os="darwin",
        arch="arm64",
        ram_mb=18432,
        gpus=[GPUInfo(
            name="Apple Silicon (M3 Pro)",
            vram_mb=18432,
            accelerator=Accelerator.MPS,
        )],
        recommended_accelerator=Accelerator.MPS,
    )


@pytest.fixture
def cuda_profile():
    """NVIDIA CUDA hardware profile (8 GB VRAM)."""
    return SystemProfile(
        os="linux",
        arch="x86_64",
        ram_mb=32768,
        gpus=[GPUInfo(
            name="NVIDIA RTX 4070",
            vram_mb=8192,
            accelerator=Accelerator.CUDA,
            compute_capability="8.9",
        )],
        recommended_accelerator=Accelerator.CUDA,
    )


@pytest.fixture
def cpu_profile():
    """CPU-only hardware profile."""
    return SystemProfile(
        os="linux",
        arch="x86_64",
        ram_mb=16384,
        gpus=[],
        recommended_accelerator=Accelerator.CPU,
    )
