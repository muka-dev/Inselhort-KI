"""Windows WMI GPU detection (integrated and discrete)."""

from __future__ import annotations

from unittest.mock import patch

from openjarvis.core.config import _detect_windows_gpu

_SYS = "openjarvis.core.config.platform.system"
_RUN = "openjarvis.core.config._run_cmd"


@patch(_SYS, return_value="Windows")
@patch(_RUN, return_value="AMD Radeon(TM)  840M Graphics|536870912")
def test_amd_igpu_uses_shared_memory(_run, _sys):
    gpu = _detect_windows_gpu()
    assert gpu is not None
    assert gpu.vendor == "amd"
    assert gpu.name.endswith("(iGPU)")
    assert gpu.vram_gb == 0.0


@patch(_SYS, return_value="Windows")
@patch(
    _RUN,
    return_value="Microsoft Basic Display Adapter|0\nAMD Radeon RX 7800 XT|4293918720",
)
def test_discrete_gpu_skips_basic_adapter(_run, _sys):
    gpu = _detect_windows_gpu()
    assert gpu is not None
    assert gpu.name == "AMD Radeon RX 7800 XT"
    assert gpu.vram_gb == 4.0  # WMI caps AdapterRAM at 4 GB


@patch(_SYS, return_value="Linux")
def test_non_windows_returns_none(_sys):
    assert _detect_windows_gpu() is None
