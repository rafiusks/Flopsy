"""
Hardware detection module.

The secret sauce — detects GPU, VRAM, and platform capabilities
to recommend compatible models and optimal settings automatically.
This is what makes Flopsy the "LM Studio of image gen".
"""

from __future__ import annotations

import platform
import psutil
from dataclasses import dataclass, field
from enum import Enum


class Accelerator(str, Enum):
    CUDA = "cuda"           # NVIDIA
    MPS = "mps"             # Apple Silicon
    ROCM = "rocm"           # AMD (Linux)
    DIRECTML = "directml"   # AMD/Intel (Windows)
    CPU = "cpu"             # Fallback


@dataclass
class GPUInfo:
    name: str
    vram_mb: int
    accelerator: Accelerator
    compute_capability: str | None = None  # CUDA only


@dataclass
class SystemProfile:
    """Complete hardware profile for model compatibility checks."""
    os: str
    arch: str
    ram_mb: int
    gpus: list[GPUInfo] = field(default_factory=list)
    recommended_accelerator: Accelerator = Accelerator.CPU

    @property
    def best_vram_mb(self) -> int:
        if not self.gpus:
            return 0
        return max(gpu.vram_mb for gpu in self.gpus)

    @property
    def has_gpu(self) -> bool:
        return len(self.gpus) > 0 and self.recommended_accelerator != Accelerator.CPU


def detect_available_backends() -> list[str]:
    """Detect which inference backends are importable on this system."""
    backends = []
    try:
        import mflux  # noqa: F401
        backends.append("mlx")
    except ImportError:
        pass
    try:
        import coremltools  # noqa: F401
        backends.append("coreml")
    except ImportError:
        pass
    try:
        import diffusers  # noqa: F401
        backends.append("diffusers")
    except ImportError:
        pass
    return backends


def detect_cuda_gpus() -> list[GPUInfo]:
    """Detect NVIDIA GPUs via PyTorch CUDA."""
    gpus = []
    try:
        import torch
        if torch.cuda.is_available():
            for i in range(torch.cuda.device_count()):
                props = torch.cuda.get_device_properties(i)
                gpus.append(GPUInfo(
                    name=props.name,
                    vram_mb=props.total_mem // (1024 * 1024),
                    accelerator=Accelerator.CUDA,
                    compute_capability=f"{props.major}.{props.minor}",
                ))
    except ImportError:
        pass
    return gpus


def detect_mps() -> list[GPUInfo]:
    """Detect Apple Silicon GPU via PyTorch MPS."""
    gpus = []
    try:
        import torch
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            # MPS doesn't expose VRAM directly — report full unified memory.
            # Actual available-at-decision-time checks happen in engine.py
            # and backend_mlx.py via psutil.virtual_memory().available.
            unified_mem = psutil.virtual_memory().total // (1024 * 1024)
            gpus.append(GPUInfo(
                name=f"Apple Silicon ({platform.processor() or 'M-series'})",
                vram_mb=unified_mem,
                accelerator=Accelerator.MPS,
            ))
    except ImportError:
        pass
    return gpus


def detect_rocm_gpus() -> list[GPUInfo]:
    """Detect AMD GPUs via ROCm (Linux)."""
    gpus = []
    try:
        import torch
        if hasattr(torch, "hip") or (torch.cuda.is_available() and "rocm" in str(getattr(torch.version, "hip", ""))):
            for i in range(torch.cuda.device_count()):
                props = torch.cuda.get_device_properties(i)
                gpus.append(GPUInfo(
                    name=props.name,
                    vram_mb=props.total_mem // (1024 * 1024),
                    accelerator=Accelerator.ROCM,
                ))
    except ImportError:
        pass
    return gpus


def detect_hardware() -> SystemProfile:
    """
    Run full hardware detection and return a SystemProfile.

    This runs all GPU detection strategies and picks the best accelerator.
    The frontend uses this to show compatible models and optimal defaults.
    """
    sys_platform = platform.system().lower()
    arch = platform.machine()
    ram_mb = psutil.virtual_memory().total // (1024 * 1024)

    gpus: list[GPUInfo] = []

    # Try each accelerator in order of preference
    gpus.extend(detect_cuda_gpus())

    if not gpus and sys_platform == "darwin":
        gpus.extend(detect_mps())

    if not gpus and sys_platform == "linux":
        gpus.extend(detect_rocm_gpus())

    # Determine the best accelerator
    if gpus:
        accelerator = gpus[0].accelerator
    else:
        accelerator = Accelerator.CPU

    return SystemProfile(
        os=sys_platform,
        arch=arch,
        ram_mb=ram_mb,
        gpus=gpus,
        recommended_accelerator=accelerator,
    )
