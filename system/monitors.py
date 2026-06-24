"""
Hardware / system telemetry monitors.

This module is the single source of truth for "what is the machine doing right
now". It runs a background polling thread that samples CPU, memory, GPU, disk
and network sensors via ``psutil`` and ``pynvml`` (NVIDIA only, with a graceful
fallback to "unavailable"), then publishes the readings as :class:`Event`
objects on the :class:`EventBus`.

Decoupling
----------
The GUI never imports ``psutil``. It only subscribes to topics like
``system.cpu`` and renders whatever payload arrives. This makes the telemetry
layer trivially mockable in tests and lets us swap the backend later (e.g. for
Linux ``sysfs``) without touching widgets.

Payload contract
----------------
Each topic carries a dataclass instance (see below) that is cheap to construct
and JSON-serialisable via :meth:`as_dict`. Widgets read fields directly.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

import psutil

from ..core.constants import Topics
from ..core.events import Event, EventBus
from ..core.exceptions import GPUNotAvailableError
from ..core.logging_setup import get_logger

_LOG = get_logger("SystemMonitor")

# pynvml is optional at runtime — only NVIDIA systems provide a GPU reading.
# `nvidia-ml-py` is the maintained package; it installs as `pynvml` for
# backwards compatibility. Import quietly, deprecation warnings suppressed.
try:
    import warnings as _warnings
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore", FutureWarning)
        import pynvml as _pynvml  # type: ignore
    _PYNVML_AVAILABLE = True
except Exception:  # pragma: no cover - hardware dependent
    _pynvml = None  # type: ignore
    _PYNVML_AVAILABLE = False


# ---------------------------------------------------------------------------
# Immutable telemetry dataclasses. These ARE the event payloads.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CpuSample:
    percent: float                      # 0..100 overall utilisation
    per_core: tuple[float, ...]         # per-core utilisation
    frequency_mhz: float                # current clock
    core_count: int                     # logical cores
    temperature_c: float | None = None  # if available

    def as_dict(self) -> dict[str, Any]:
        return {
            "percent": self.percent,
            "per_core": list(self.per_core),
            "frequency_mhz": self.frequency_mhz,
            "core_count": self.core_count,
            "temperature_c": self.temperature_c,
        }


@dataclass(frozen=True)
class MemorySample:
    total_gb: float
    used_gb: float
    percent: float          # 0..100
    swap_percent: float     # 0..100

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_gb": self.total_gb, "used_gb": self.used_gb,
            "percent": self.percent, "swap_percent": self.swap_percent,
        }


@dataclass(frozen=True)
class GpuSample:
    name: str
    percent: float | None              # 0..100, None if unsupported
    memory_percent: float | None       # 0..100
    memory_used_mb: float | None
    memory_total_mb: float | None
    temperature_c: float | None

    @property
    def available(self) -> bool:
        return self.percent is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "percent": self.percent,
            "memory_percent": self.memory_percent,
            "memory_used_mb": self.memory_used_mb,
            "memory_total_mb": self.memory_total_mb,
            "temperature_c": self.temperature_c,
        }


@dataclass(frozen=True)
class DiskSample:
    total_gb: float
    used_gb: float
    percent: float
    read_mb_s: float
    write_mb_s: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_gb": self.total_gb, "used_gb": self.used_gb,
            "percent": self.percent,
            "read_mb_s": self.read_mb_s, "write_mb_s": self.write_mb_s,
        }


@dataclass(frozen=True)
class NetworkSample:
    upload_mb_s: float
    download_mb_s: float
    is_online: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "upload_mb_s": self.upload_mb_s,
            "download_mb_s": self.download_mb_s,
            "is_online": self.is_online,
        }


@dataclass(frozen=True)
class HealthSample:
    """Roll-up "system health" score (0..100) derived from CPU + memory + disk.

    Higher is healthier. Used by the dashboard's headline gauge.
    """
    score: float
    status: str          # "excellent" | "good" | "fair" | "poor"
    cpu: float
    memory: float
    disk: float

    @staticmethod
    def classify(score: float) -> str:
        if score >= 80:
            return "excellent"
        if score >= 60:
            return "good"
        if score >= 40:
            return "fair"
        return "poor"

    def as_dict(self) -> dict[str, Any]:
        return {"score": self.score, "status": self.status,
                "cpu": self.cpu, "memory": self.memory, "disk": self.disk}


# ---------------------------------------------------------------------------
# Individual samplers — pure functions, easy to unit test
# ---------------------------------------------------------------------------

def sample_cpu() -> CpuSample:
    percent = psutil.cpu_percent(interval=None)
    per_core = tuple(psutil.cpu_percent(interval=None, percpu=True))
    try:
        freq = psutil.cpu_freq()
        freq_mhz = float(freq.current) if freq else 0.0
    except RuntimeError:
        freq_mhz = 0.0
    core_count = psutil.cpu_count(logical=True) or 0
    temp = _read_cpu_temp()
    return CpuSample(percent, per_core, freq_mhz, core_count, temp)


def _read_cpu_temp() -> float | None:
    """Best-effort CPU temperature. Returns None when not exposed (Windows)."""
    try:
        temps = psutil.sensors_temperatures()  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError):
        return None
    if not temps:
        return None
    for key in ("coretemp", "cpu_thermal", "k10temp", "acpitz"):
        if key in temps and temps[key]:
            return float(temps[key][0].current)
    # fallback: first available
    for entries in temps.values():
        if entries:
            return float(entries[0].current)
    return None


def sample_memory() -> MemorySample:
    vm = psutil.virtual_memory()
    sm = psutil.swap_memory()
    return MemorySample(
        total_gb=round(vm.total / 1024**3, 2),
        used_gb=round(vm.used / 1024**3, 2),
        percent=vm.percent,
        swap_percent=sm.percent,
    )


def sample_disk() -> DiskSample:
    usage = psutil.disk_usage("/")
    counters = psutil.disk_io_counters()
    # psutil reports bytes since boot; the rate per second is computed by the
    # monitor thread (which knows the delta between samples). For a single
    # snapshot we expose 0 and let the threaded loop fill it in.
    read_mb_s = 0.0
    write_mb_s = 0.0
    if counters:
        read_mb_s = round(counters.read_bytes / 1024**2, 1)
        write_mb_s = round(counters.write_bytes / 1024**2, 1)
    return DiskSample(
        total_gb=round(usage.total / 1024**3, 2),
        used_gb=round(usage.used / 1024**3, 2),
        percent=usage.percent,
        read_mb_s=read_mb_s,
        write_mb_s=write_mb_s,
    )


def sample_network(prev_counters: Any | None = None, prev_time: float | None = None) -> NetworkSample:
    """Network throughput. Pass the previous counters + timestamp to get MB/s."""
    counters = psutil.net_io_counters()
    now = time.time()
    up = down = 0.0
    online = _check_online()
    if prev_counters is not None and prev_time is not None:
        dt = max(now - prev_time, 1e-6)
        up = (counters.bytes_sent - prev_counters.bytes_sent) / 1024**2 / dt
        down = (counters.bytes_recv - prev_counters.bytes_recv) / 1024**2 / dt
    return NetworkSample(upload_mb_s=round(up, 3), download_mb_s=round(down, 3), is_online=online)


def _check_online() -> bool:
    """Cheap connectivity check: a socket is up AND has an address. No DNS hit."""
    try:
        # If any non-loopback IPv4 address exists we consider the link "up".
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
    except RuntimeError:
        return False
    for name, st in stats.items():
        if not st.isup or name.lower().startswith(("lo", "loopback")):
            continue
        for addr in addrs.get(name, []):
            if addr.family.name in ("AF_INET", "AF_INET6") and not addr.address.startswith(("127.", "169.254")):
                return True
    return False


# ---------------------------------------------------------------------------
# GPU sampling via pynvml (NVIDIA only)
# ---------------------------------------------------------------------------

class GpuSampler:
    """Wraps pynvml so the monitor thread doesn't re-init every tick.

    Constructed once; :meth:`sample` is cheap. If no NVIDIA GPU is present the
    constructor raises :class:`GPUNotAvailableError` and the monitor falls back
    to publishing an "unavailable" :class:`GpuSample`.
    """

    def __init__(self) -> None:
        if not _PYNVML_AVAILABLE:
            raise GPUNotAvailableError("pynvml is not installed")
        try:
            _pynvml.nvmlInit()
            self._count = _pynvml.nvmlDeviceGetCount()
            self._handle = _pynvml.nvmlDeviceGetHandleByIndex(0)
            self.name = _pynvml.nvmlDeviceGetName(self._handle)
            if isinstance(self.name, bytes):
                self.name = self.name.decode("utf-8", "replace")
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise GPUNotAvailableError(f"nvml init failed: {exc}") from exc

    def sample(self) -> GpuSample:
        try:
            util = _pynvml.nvmlDeviceGetUtilizationRates(self._handle)
            mem = _pynvml.nvmlDeviceGetMemoryInfo(self._handle)
            try:
                temp = float(_pynvml.nvmlDeviceGetTemperature(
                    self._handle, _pynvml.NVML_TEMPERATURE_GPU))
            except Exception:
                temp = None
            return GpuSample(
                name=self.name,
                percent=float(util.gpu),
                memory_percent=float(mem.used / mem.total * 100) if mem.total else 0.0,
                memory_used_mb=round(mem.used / 1024**2, 1),
                memory_total_mb=round(mem.total / 1024**2, 1),
                temperature_c=temp,
            )
        except Exception as exc:  # pragma: no cover
            _LOG.warning("GPU sample failed: {}", exc)
            return GpuSample(self.name, None, None, None, None, None)

    def shutdown(self) -> None:
        try:
            _pynvml.nvmlShutdown()
        except Exception:  # pragma: no cover
            pass


# ---------------------------------------------------------------------------
# SystemMonitor — threaded controller
# ---------------------------------------------------------------------------

class SystemMonitor:
    """Polls every subsystem on a fixed cadence and publishes events.

    Parameters
    ----------
    event_bus:
        Where telemetry events are published.
    interval:
        Seconds between full sample cycles.
    report_gpu_unavailable:
        When ``True`` (and no NVIDIA GPU is present) the monitor still
        publishes a ``system.gpu`` event carrying a sentinel sample so widgets
        can display "N/A" rather than disappearing.
    """

    SENTINEL_GPU = GpuSample("N/A", None, None, None, None, None)

    def __init__(
        self,
        event_bus: EventBus,
        *,
        interval: float = 1.5,
        report_gpu_unavailable: bool = True,
    ) -> None:
        self._bus = event_bus
        self._interval = max(0.2, interval)
        self._report_gpu_unavailable = report_gpu_unavailable
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._gpu: GpuSampler | None = None
        self._prev_net: Any | None = None
        self._prev_net_time: float | None = None
        # Prime psutil's interval-less CPU sampler so the first reading is real.
        try:
            psutil.cpu_percent(interval=None)
            psutil.cpu_percent(interval=None, percpu=True)
        except RuntimeError:
            pass

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        # Lazily initialise the GPU sampler; absence is non-fatal.
        try:
            self._gpu = GpuSampler()
            _LOG.info("GPU monitor initialised: {}", self._gpu.name)
        except GPUNotAvailableError as exc:
            self._gpu = None
            if self._report_gpu_unavailable:
                _LOG.info("GPU monitoring unavailable: {}", exc)
            else:
                _LOG.debug("GPU monitoring disabled")

        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="NexusSystemMonitor", daemon=True
        )
        self._thread.start()
        _LOG.info("SystemMonitor started (interval={}s)", self._interval)

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._gpu is not None:
            self._gpu.shutdown()
            self._gpu = None
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        _LOG.info("SystemMonitor stopped")

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._cycle()
            except Exception:  # noqa: BLE001 - keep the loop alive
                _LOG.exception("SystemMonitor cycle failed")
            self._stop.wait(self._interval)

    def _cycle(self) -> None:
        """Sample all subsystems once and publish. Safe to call directly in tests."""
        cpu = sample_cpu()
        mem = sample_memory()
        disk = sample_disk()

        net = sample_network(self._prev_net, self._prev_net_time)
        self._prev_net = psutil.net_io_counters()
        self._prev_net_time = time.time()

        gpu = self._gpu.sample() if self._gpu is not None else self.SENTINEL_GPU

        health = _compute_health(cpu.percent, mem.percent, disk.percent)

        self._publish(Topics.SYSTEM_CPU, cpu)
        self._publish(Topics.SYSTEM_MEMORY, mem)
        self._publish(Topics.SYSTEM_DISK, disk)
        self._publish(Topics.SYSTEM_NETWORK, net)
        if self._gpu is not None or self._report_gpu_unavailable:
            self._publish(Topics.SYSTEM_GPU, gpu)
        self._publish(Topics.SYSTEM_HEALTH, health)

    def _publish(self, topic: str, payload: Any) -> None:
        self._bus.publish(Event(topic=topic, payload=payload, source="SystemMonitor"))


def _compute_health(cpu: float, memory: float, disk: float) -> HealthSample:
    """Weighted health score. CPU dominates because it is the noisiest signal."""
    # Each component contributes a 0..100 "headroom" value; average them with
    # weights summing to 1.0.
    cpu_h = max(0.0, 100.0 - cpu)
    mem_h = max(0.0, 100.0 - memory)
    disk_h = max(0.0, 100.0 - disk)
    score = round(cpu_h * 0.5 + mem_h * 0.3 + disk_h * 0.2, 1)
    return HealthSample(score=score, status=HealthSample.classify(score),
                        cpu=cpu, memory=memory, disk=disk)


__all__ = [
    "CpuSample", "MemorySample", "GpuSample", "DiskSample",
    "NetworkSample", "HealthSample",
    "sample_cpu", "sample_memory", "sample_disk", "sample_network",
    "GpuSampler", "SystemMonitor",
]
