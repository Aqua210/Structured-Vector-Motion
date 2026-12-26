"""Deterministic synthetic fixtures and a separate, optional scaling benchmark."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
import tracemalloc
from typing import Any

from prototype.mask_geometry import a014_producers as producers
from prototype.mask_geometry import experiments_a014 as selection
from prototype.mask_geometry import mask_geometry as mg


def concentric_nesting(size: int = 41) -> dict[str, Any]:
    """Build four separated levels: three rings and one island, plus extra holes."""
    _, np = mg._opencv()
    mask = np.zeros((size, size), dtype=np.uint8)
    mask[2:38, 2:38] = 255
    mask[6:34, 6:34] = 0
    mask[8:32, 8:32] = 255
    mask[12:28, 12:28] = 0
    mask[14:26, 14:26] = 255
    mask[18:22, 18:22] = 0
    mask[19:21, 19:21] = 255
    # Two small holes inside the outermost ring, away from the nested rings.
    mask[3:5, 20:22] = 0
    mask[35:37, 20:22] = 0
    return {
        "mask": mask,
        "size": size,
        "levels": 4,
        "outer_holes": 3,
        "expected_pixels": int((mask == 255).sum()),
    }


def solid_square(size: int, margin: int = 2) -> Any:
    _, np = mg._opencv()
    mask = np.zeros((size, size), dtype=np.uint8)
    mask[margin : size - margin, margin : size - margin] = 255
    return mask


def diagonal_contact_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((6, 6), dtype=np.uint8)
    mask[1:3, 1:3] = 255
    mask[3:5, 3:5] = 255
    return mask


def one_pixel_noise_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((8, 8), dtype=np.uint8)
    mask[1:4, 1:4] = 255
    mask[6, 6] = 255
    return mask


def thin_line_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((8, 8), dtype=np.uint8)
    mask[3, 1:7] = 255
    return mask


def high_noise_mask(size: int = 256, density: float = 0.03) -> Any:
    _, np = mg._opencv()
    rng = np.random.default_rng(20261203)
    mask = (rng.random((size, size)) < density).astype(np.uint8) * 255
    return mask


def rss_bytes() -> int:
    if sys.platform == "win32":
        return _windows_rss()
    try:
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except Exception:
        return 0


def _windows_rss() -> int:
    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = getattr(kernel32, "K32GetProcessMemoryInfo", None)
    if function is None:
        function = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    function.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ProcessMemoryCounters),
        ctypes.c_ulong,
    ]
    function.restype = ctypes.c_int
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    process = kernel32.GetCurrentProcess()
    success = function(process, ctypes.byref(counters), counters.cb)
    return int(counters.WorkingSetSize) if success else 0


def measure_with_rss(function: Any, interval: float = 0.01) -> dict[str, Any]:
    baseline = rss_bytes()
    samples: list[int] = []
    stop = threading.Event()

    def sample() -> None:
        while not stop.wait(interval):
            samples.append(rss_bytes())

    sampler = threading.Thread(target=sample, daemon=True)
    tracemalloc.start()
    sampler.start()
    start = time.perf_counter()
    try:
        result = function()
    finally:
        elapsed = time.perf_counter() - start
        stop.set()
        sampler.join(timeout=1.0)
        _, tracemalloc_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    peak = max(samples + [baseline, rss_bytes()])
    return {
        "result": result,
        "seconds": elapsed,
        "tracemalloc_peak": tracemalloc_peak,
        "baseline_rss": baseline,
        "peak_rss": peak,
        "rss_delta": peak - baseline,
    }


def geometry_stats(geometry: dict[str, Any], mask: Any) -> dict[str, Any]:
    cv2, np = mg._opencv()
    foreground = int(np.count_nonzero(mask == 255))
    area = selection.polygon_set_area(geometry)
    x, y, width, height = cv2.boundingRect(mask)
    pixel_bounds = [x, y, x + width, y + height]
    vertex_count = sum(
        len(polygon["exterior"]) - 1 + sum(len(hole) - 1 for hole in polygon["holes"])
        for polygon in geometry["polygons"]
    )
    return {
        "foreground_pixels": foreground,
        "polygon_area": area,
        "area_error": (area - foreground) / foreground if foreground else 0.0,
        "bounds": list(geometry["bounds"]),
        "pixel_bounds": pixel_bounds,
        "bounds_match": list(geometry["bounds"]) == [float(value) for value in pixel_bounds],
        "polygon_count": len(geometry["polygons"]),
        "vertex_count": vertex_count,
        "hole_counts": [len(polygon["holes"]) for polygon in geometry["polygons"]],
    }


def _l_shape_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((10, 10), dtype=np.uint8)
    mask[1:8, 1:4] = 255
    mask[6:8, 1:8] = 255
    return mask


def _border_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((8, 8), dtype=np.uint8)
    mask[0:4, 0:4] = 255
    return mask


def _single_pixel_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((8, 8), dtype=np.uint8)
    mask[3, 3] = 255
    return mask


def _two_components_mask() -> Any:
    _, np = mg._opencv()
    mask = np.zeros((10, 12), dtype=np.uint8)
    mask[1:5, 1:5] = 255
    mask[5:9, 7:11] = 255
    return mask


def _interior_high_noise_mask(size: int = 256, density: float = 0.03) -> Any:
    mask = high_noise_mask(size, density)
    mask[:2, :] = 0
    mask[-2:, :] = 0
    mask[:, :2] = 0
    mask[:, -2:] = 0
    return mask


def fixture_matrix() -> dict[str, Any]:
    _, np = mg._opencv()
    return {
        "solid-16": solid_square(16),
        "l-shape": _l_shape_mask(),
        "two-components": _two_components_mask(),
        "diagonal-contact": diagonal_contact_mask(),
        "one-pixel-noise": one_pixel_noise_mask(),
        "thin-line-1x6": thin_line_mask(),
        "complex-holes-41": concentric_nesting()["mask"],
        "high-noise-256": _interior_high_noise_mask(256, 0.03),
        "border-touching": _border_mask(),
        "single-pixel": _single_pixel_mask(),
        "empty": np.zeros((8, 8), dtype=np.uint8),
        "full-foreground": np.full((8, 8), 255, dtype=np.uint8),
    }


def cross_resolution_rows(
    sizes: tuple[int, ...] = (128, 256, 512),
    native_only: tuple[int, ...] = (1024,),
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for size in (*sizes, *native_only):
        mask = solid_square(size)
        native_measured = measure_with_rss(
            lambda mask=mask: producers.native_geometry(mask), interval=0.002
        )
        native_geometry, native_meta = native_measured["result"]
        native_stats = geometry_stats(native_geometry, mask)
        row: dict[str, Any] = {
            "size": size,
            "foreground_pixels": native_stats["foreground_pixels"],
            "native": {
                "seconds": native_measured["seconds"],
                "tracemalloc_peak": native_measured["tracemalloc_peak"],
                "baseline_rss": native_measured["baseline_rss"],
                "peak_rss": native_measured["peak_rss"],
                "rss_delta": native_measured["rss_delta"],
                "area_error": native_stats["area_error"],
                "polygon_area": native_stats["polygon_area"],
                "polygon_count": native_stats["polygon_count"],
                "vertex_count": native_stats["vertex_count"],
                "skipped_polygons": native_meta["skipped_polygons"],
            },
        }
        if size in sizes:
            try:
                pixel_measured = measure_with_rss(
                    lambda mask=mask: producers.python_set_geometry(mask, max_foreground=5_000_000),
                    interval=0.05,
                )
                pixel_geometry, pixel_meta = pixel_measured["result"]
                pixel_stats = geometry_stats(pixel_geometry, mask)
                row["pixel_edge"] = {
                    "seconds": pixel_measured["seconds"],
                    "tracemalloc_peak": pixel_measured["tracemalloc_peak"],
                    "baseline_rss": pixel_measured["baseline_rss"],
                    "peak_rss": pixel_measured["peak_rss"],
                    "rss_delta": pixel_measured["rss_delta"],
                    "area_error": pixel_stats["area_error"],
                    "polygon_area": pixel_stats["polygon_area"],
                    "polygon_count": pixel_stats["polygon_count"],
                    "vertex_count": pixel_stats["vertex_count"],
                    "component_count": pixel_meta["component_count"],
                }
            except (mg.MaskGeometryError, producers.ProducerError) as error:
                row["pixel_edge"] = {"status": selection._candidate_error(error)}
        rows.append(row)
    return rows


def run_all() -> dict[str, Any]:
    fixtures = fixture_matrix()
    return {
        "profile": "a014-producer-selection@0.2",
        "fixtures": {name: selection.select_geometry(mask) for name, mask in fixtures.items()},
        "cross_resolution": cross_resolution_rows(),
    }


if __name__ == "__main__":
    print(json.dumps(run_all(), indent=2, sort_keys=True))
