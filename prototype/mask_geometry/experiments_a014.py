"""A-014 single-frame producer selection. The result is prototype evidence only."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import shapely

from prototype.mask_geometry import a014_producers as producers
from prototype.mask_geometry import mask_geometry as mg
from svm.backends.geometry import GeometryBackendError

PIXEL_EDGE_FOREGROUND_LIMIT = 200_000
NATIVE_AREA_TOLERANCE = 0.01
GEOMETRY_TOLERANCE = 1e-9


class A014Error(RuntimeError):
    pass


def _validate_mask(mask: Any) -> None:
    try:
        producers.validate_mask(mask)
    except producers.ProducerError as exc:
        raise A014Error(str(exc)) from exc


def mask_facts(mask: Any) -> dict[str, Any]:
    """Deterministic structural facts used for warnings and policy decisions."""

    _validate_mask(mask)
    cv2, np = mg._opencv()
    height, width = mask.shape
    foreground = int(np.count_nonzero(mask == 255))
    border_touching = bool(
        np.any(mask[0, :] == 255)
        or np.any(mask[-1, :] == 255)
        or np.any(mask[:, 0] == 255)
        or np.any(mask[:, -1] == 255)
    )
    if foreground == 0:
        return {
            "width": width,
            "height": height,
            "foreground_pixels": 0,
            "foreground_ratio": 0.0,
            "empty": True,
            "full_foreground": False,
            "components4": 0,
            "components8": 0,
            "diagonal_touching": False,
            "min_component_pixels": 0,
            "max_component_pixels": 0,
            "degenerate_components": 0,
            "single_pixel_components": 0,
            "border_touching": border_touching,
        }
    # A local pinch can occur even when both corners connect elsewhere.
    a, b = mask[:-1, :-1], mask[:-1, 1:]
    c, d = mask[1:, :-1], mask[1:, 1:]
    pinch = bool(np.any((a == d) & (b == c) & (a != b)))
    count4, _ = cv2.connectedComponents(mask, connectivity=4)
    count8, labels8 = cv2.connectedComponents(mask, connectivity=8)
    sizes = [
        int(size)
        for label, size in enumerate(np.bincount(labels8.ravel()))
        if label != 0 and size > 0
    ]
    return {
        "width": width,
        "height": height,
        "foreground_pixels": foreground,
        "foreground_ratio": foreground / (width * height),
        "empty": False,
        "full_foreground": foreground == width * height,
        "components4": count4 - 1,
        "components8": count8 - 1,
        "diagonal_touching": pinch,
        "min_component_pixels": min(sizes) if sizes else 0,
        "max_component_pixels": max(sizes) if sizes else 0,
        "degenerate_components": sum(1 for size in sizes if size < 4),
        "single_pixel_components": sum(1 for size in sizes if size == 1),
        "border_touching": border_touching,
    }


def polygon_set_area(geometry: dict[str, Any]) -> float:
    return sum(
        mg._ring_area(polygon["exterior"]) - sum(mg._ring_area(hole) for hole in polygon["holes"])
        for polygon in geometry["polygons"]
    )


def _check_tolerance(value: float) -> None:
    if type(value) not in (float, int) or not 0 <= value <= NATIVE_AREA_TOLERANCE:
        raise A014Error("INVALID_NATIVE_AREA_TOLERANCE")


def _shape(geometry: dict[str, Any], *, native: bool) -> tuple[Any, list[str], int]:
    """Check the actual closed rings before GEOS has a chance to auto-close them."""
    if not isinstance(geometry, dict) or geometry.get("kind") != "polygon_set":
        raise A014Error("INVALID_POLYGON_SET")
    polygons = geometry.get("polygons")
    if not isinstance(polygons, list) or not polygons:
        raise A014Error("EMPTY_POLYGON_SET")
    issues = []
    shapes = []
    outside = 0
    for i, poly in enumerate(polygons):
        if not isinstance(poly, dict) or not isinstance(poly.get("holes"), list):
            raise A014Error("INVALID_POLYGON")
        for j, ring in enumerate([poly.get("exterior"), *poly["holes"]]):
            if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
                raise A014Error("INVALID_CLOSED_RING")
            for point in ring:
                if (
                    not isinstance(point, list)
                    or len(point) != 2
                    or any(
                        type(v) not in (float, int) or not 0 <= v <= 2**31 - 1 or int(v) != v
                        for v in point
                    )
                ):
                    raise A014Error("INVALID_GRID_POINT")
            for (x, y), (u, v) in zip(ring[:-1], ring[1:], strict=True):
                if (x, y) == (u, v) or (
                    x != u and y != v and (not native or abs(x - u) != abs(y - v))
                ):
                    raise A014Error("INVALID_GRID_EDGE")
            if not shapely.is_ring(shapely.LineString(ring)):
                issues.append(f"polygons[{i}].rings[{j}]")
        shape = shapely.Polygon(poly["exterior"], poly["holes"])
        if poly["holes"]:
            shell = shapely.Polygon(poly["exterior"])
            outside += sum(not shapely.contains_properly(shell, hole) for hole in shape.interiors)
        shapes.append(shape)
    return shapely.MultiPolygon(shapes), issues, outside


def _coverage(mask: Any, shape: Any, *, native: bool) -> dict[str, Any]:
    """Visit every pixel in bounded tiles, independently of the reported bounding box."""
    _, np = mg._opencv()
    height, width = mask.shape
    # OpenCV represents boundary pixels by integer centers. Pixel edges lie
    # on the integer grid and enclose samples at the half-integer centers.
    offset = 0.0 if native else 0.5
    shapely.prepare(shape)
    missed = spurious = 0
    for y in range(0, height, 256):
        for x in range(0, width, 1024):
            target = mask[y : y + 256, x : x + 1024] == 255
            xs = np.arange(x, x + target.shape[1]) + offset
            ys = np.arange(y, y + target.shape[0]) + offset
            covered = shapely.intersects_xy(shape, xs[None, :], ys[:, None])
            missed += int(np.count_nonzero(target & ~covered))
            spurious += int(np.count_nonzero(~target & covered))
    total = int(np.count_nonzero(mask))
    return dict(
        foreground_pixels=total,
        foreground_checked=total,
        background_checked=mask.size - total,
        missed_foreground_centers=missed,
        spurious_background_centers=spurious,
        coverage_sampled=False,
        foreground_coverage=1 - missed / total if total else 0.0,
    )


def _verify(mask: Any, geometry: dict[str, Any], *, native: bool) -> dict[str, Any]:
    _validate_mask(mask)
    shape, issues, outside = _shape(geometry, native=native)
    prefix = "NATIVE" if native else "PIXEL_EDGE"
    failures = []
    if issues:
        failures.append(prefix + "_SELF_TOUCHING_RING")
    if outside:
        failures.append(prefix + "_HOLE_INCONSISTENT")
    valid = bool(shapely.is_valid(shape) and shapely.is_simple(shape.boundary))
    if not valid:
        failures.append(prefix + "_INVALID_TOPOLOGY")
    pixels = _pixel_bounds(mask)
    expected = list(pixels)
    if native:
        expected[2] -= 1
        expected[3] -= 1
    bounds = list(shape.bounds)
    if bounds != expected or geometry.get("bounds") != bounds:
        failures.append(prefix + "_BOUNDS_MISMATCH")
    total = int((mask == 255).sum())
    if total == 0:
        failures.append("EMPTY_MASK")
    area = polygon_set_area(geometry)
    result = dict(
        ring_count=sum(1 + len(p["holes"]) for p in geometry["polygons"]),
        rings_simple=not issues,
        ring_issues=issues,
        holes_outside_exterior=outside,
        holes_ok=not outside,
        polygon_area=area,
        vertex_count=_vertex_count(geometry),
        bounds=bounds,
        pixel_bounds=pixels,
        foreground_pixels=total,
        bounds_match=bounds == expected and geometry.get("bounds") == bounds,
        topology_valid=valid,
        coverage_complete=False,
        failures=failures,
    )
    if valid:
        result.update(_coverage(mask, shape, native=native))
        result["coverage_complete"] = True
        missed = result["missed_foreground_centers"]
        extra = result["spurious_background_centers"]
        if missed or (native and extra):
            failures.append(prefix + "_COVERAGE_INCOMPLETE")
        if extra and not native:
            failures.append("PIXEL_EDGE_SPURIOUS_BACKGROUND")
    return result


def verify_pixel_edge(mask: Any, geometry: dict[str, Any]) -> dict[str, Any]:
    checks = _verify(mask, geometry, native=False)
    total = checks["foreground_pixels"]
    delta = checks["polygon_area"] - total
    checks["area_error"] = delta / total if total else None
    checks["area_matches"] = abs(delta) <= GEOMETRY_TOLERANCE
    if not checks["area_matches"]:
        checks["failures"].append("PIXEL_EDGE_AREA_MISMATCH")
    checks["ok"] = not checks["failures"]
    return checks


def _check_metadata(
    meta: dict[str, Any], geometry: dict[str, Any], checks: dict[str, Any], *, native: bool
) -> None:
    prefix = "NATIVE" if native else "PIXEL_EDGE"
    if not isinstance(meta, dict):
        raise A014Error("INVALID_METADATA")
    polygons = geometry["polygons"]
    counts = [len(p["holes"]) for p in polygons]
    expected = {"polygon_count": len(polygons), "foreground_pixels": checks["foreground_pixels"]}
    if not native:
        expected["component_count"] = len(polygons)
    actual = meta.get("hole_counts")
    if (
        any(type(meta.get(k)) is not int or meta[k] != n for k, n in expected.items())
        or not isinstance(actual, list)
        or any(type(n) is not int for n in actual)
        or actual != counts
    ):
        checks["failures"].append(prefix + "_METADATA_MISMATCH")


def _raster_topology(mask: Any, geometry: dict[str, Any]) -> tuple[bool, int]:
    """Reconstruct nesting from pixels without using the producer's contour tree.

    Pad with outside background. Just above the first row-major pixel of
    each component lies its parent component of the opposite color.
    """
    cv2, np = mg._opencv()
    padded = np.pad(mask, 1)
    nf, fg = cv2.connectedComponents(padded, connectivity=8)
    nb, bg = cv2.connectedComponents(255 - padded, connectivity=4)
    # First occurrences are indexed by label. Label zero is the opposite
    # color. The padded exterior is the only root.
    _, fi = np.unique(fg, return_index=True)
    _, bi = np.unique(bg, return_index=True)
    stride = padded.shape[1]
    # Connected-components implementations need not label the exterior first.
    holes = np.arange(1, nb)
    holes = holes[holes != bg[0, 0]]
    owners = fg.ravel()[bi[holes] - stride]
    counts = np.bincount(owners, minlength=nf)
    depths = np.zeros(nf + nb, dtype=np.int32)
    indices = np.concatenate((fi[1:], bi[holes]))
    children = np.concatenate((np.arange(1, nf), nf + holes))
    parents = np.concatenate((nf + bg.ravel()[fi[1:] - stride], owners))
    for i in np.argsort(indices):
        depths[children[i]] = depths[parents[i]] + 1
    max_depth = int(depths.max()) - 1
    seen = set()
    for poly in geometry["polygons"]:
        x, y = poly["exterior"][0]
        label = int(fg[int(y) + 1, int(x) + 1])
        if not label or label in seen or counts[label] != len(poly["holes"]):
            return False, max_depth
        seen.add(label)
    return len(seen) == nf - 1, max_depth


def verify_native(
    mask: Any,
    geometry: dict[str, Any],
    meta: dict[str, Any],
    *,
    area_tolerance: float = NATIVE_AREA_TOLERANCE,
) -> dict[str, Any]:
    _check_tolerance(area_tolerance)
    keys = ("skipped_polygons", "skipped_holes", "hole_count", "contour_count", "exterior_count")
    if not isinstance(meta, dict) or any(type(meta.get(k)) is not int or meta[k] < 0 for k in keys):
        raise A014Error("INVALID_CONTOUR_COUNTS")
    checks = _verify(mask, geometry, native=True)
    failures = checks["failures"]
    total = checks["foreground_pixels"]
    error = (checks["polygon_area"] - total) / total if total else None
    holes = sum(len(p["holes"]) for p in geometry["polygons"])
    expected = meta["hole_count"] - meta["skipped_holes"]
    if meta["skipped_polygons"] or meta["skipped_holes"]:
        failures.append("NATIVE_SKIPPED_CONTOURS")
    if error is None or abs(error) > area_tolerance:
        failures.append("NATIVE_AREA_CONVENTION")
    if holes != expected:
        failures.append("NATIVE_HOLE_COUNT_MISMATCH")
    if (
        meta["contour_count"] != meta["exterior_count"] + meta["hole_count"]
        or len(geometry["polygons"]) != meta["exterior_count"] - meta["skipped_polygons"]
    ):
        failures.append("NATIVE_CONTOUR_COUNT_MISMATCH")
    _check_metadata(meta, geometry, checks, native=True)
    if checks["bounds_match"] and checks["topology_valid"] and total:
        matches, depth = _raster_topology(mask, geometry)
        checks["raster_max_depth"] = depth
        if not matches:
            checks["holes_ok"] = False
            failures.append("NATIVE_RASTER_TOPOLOGY_MISMATCH")
        if (
            type(meta.get("max_depth")) is not int
            or meta["max_depth"] != depth
            or type(meta.get("hierarchy_levels")) is not int
            or meta["hierarchy_levels"] != depth // 2 + 1
        ):
            failures.append("NATIVE_HIERARCHY_MISMATCH")
    checks.update(
        area_error_vs_foreground=error,
        area_tolerance=area_tolerance,
        area_convention_ok=error is not None and abs(error) <= area_tolerance,
        polygon_holes=holes,
        expected_holes=expected,
        skipped_polygons=meta["skipped_polygons"],
        skipped_holes=meta["skipped_holes"],
        contour_count=meta["contour_count"],
        ok=not failures,
    )
    return checks


def _pixel_bounds(mask: Any) -> list[int]:
    cv2, _ = mg._opencv()
    x, y, width, height = cv2.boundingRect(mask)
    return [x, y, x + width, y + height]


def _vertex_count(geometry: dict[str, Any]) -> int:
    return sum(
        len(polygon["exterior"]) - 1 + sum(len(hole) - 1 for hole in polygon["holes"])
        for polygon in geometry["polygons"]
    )


def _geometry_digest(geometry: dict[str, Any]) -> str:
    payload = json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _candidate_error(error: Exception) -> str:
    code = getattr(error, "code", None)
    if isinstance(code, str):
        return code
    return str(error)


def select_geometry(
    mask: Any,
    *,
    profile: str = "balanced",
    pixel_edge_foreground_limit: int = PIXEL_EDGE_FOREGROUND_LIMIT,
    native_area_tolerance: float = NATIVE_AREA_TOLERANCE,
) -> dict[str, Any]:
    """Choose a producer only when its independent completeness check passes."""

    if not isinstance(profile, str) or profile not in {"exact", "balanced", "native-evidence"}:
        raise A014Error(f"UNKNOWN_PROFILE: {profile}")
    if type(pixel_edge_foreground_limit) is not int or pixel_edge_foreground_limit < 0:
        raise A014Error("INVALID_FOREGROUND_LIMIT")
    _check_tolerance(native_area_tolerance)
    facts = mask_facts(mask)
    warnings: list[str] = []
    if facts["degenerate_components"]:
        warnings.append("DEGENERATE_COMPONENTS")
    if facts["single_pixel_components"]:
        warnings.append("SINGLE_PIXEL_COMPONENTS")
    if facts["diagonal_touching"]:
        warnings.append("DIAGONAL_TOUCH")
    if facts["components8"] > 1:
        warnings.append("MULTIPLE_COMPONENTS")
    if facts["components8"] > 100:
        warnings.append("HIGH_COMPONENT_COUNT")
    result: dict[str, Any] = {
        "profile": profile,
        "decision": "REJECT",
        "reasons": [],
        "warnings": warnings,
        "mask_facts": facts,
        "candidates": {},
    }
    if facts["empty"]:
        result["reasons"] = [{"producer": "policy", "code": "EMPTY_MASK"}]
        return result
    if facts["full_foreground"]:
        result["reasons"] = [{"producer": "policy", "code": "FULL_FOREGROUND_MASK"}]
        return result
    if facts["border_touching"]:
        result["reasons"] = [{"producer": "policy", "code": "BORDER_TOUCHING_COMPONENT"}]
        return result

    if profile in {"exact", "balanced"}:
        if facts["foreground_pixels"] > pixel_edge_foreground_limit:
            result["candidates"]["pixel_edge"] = {
                "status": "SKIPPED",
                "code": "PIXEL_EDGE_RESOURCE_LIMIT",
                "foreground_limit": pixel_edge_foreground_limit,
            }
        else:
            try:
                geometry, meta = producers.python_set_geometry(
                    mask, max_foreground=pixel_edge_foreground_limit
                )
                verification = verify_pixel_edge(mask, geometry)
                _check_metadata(meta, geometry, verification, native=False)
                verification["ok"] = not verification["failures"]
                result["candidates"]["pixel_edge"] = {
                    "status": "ACCEPTED" if verification["ok"] else "REJECTED",
                    "code": None if verification["ok"] else "PIXEL_EDGE_INCOMPLETE",
                    "checks": verification,
                    "meta": meta,
                    "geometry_digest": _geometry_digest(geometry),
                }
            except (
                mg.MaskGeometryError,
                producers.ProducerError,
                GeometryBackendError,
                A014Error,
            ) as error:
                result["candidates"]["pixel_edge"] = {
                    "status": "REJECTED",
                    "code": _candidate_error(error),
                }

    if profile in {"native-evidence", "balanced"}:
        try:
            geometry, meta = producers.native_geometry(mask)
            verification = verify_native(mask, geometry, meta, area_tolerance=native_area_tolerance)
            result["candidates"]["native"] = {
                "status": "ACCEPTED" if verification["ok"] else "REJECTED",
                "code": None if verification["ok"] else "NATIVE_INCOMPLETE",
                "checks": verification,
                "meta": meta,
                "geometry_digest": _geometry_digest(geometry),
            }
        except (
            mg.MaskGeometryError,
            producers.ProducerError,
            GeometryBackendError,
            A014Error,
        ) as error:
            result["candidates"]["native"] = {
                "status": "REJECTED",
                "code": _candidate_error(error),
            }

    pixel_accepted = result["candidates"].get("pixel_edge", {}).get("status") == "ACCEPTED"
    native_accepted = result["candidates"].get("native", {}).get("status") == "ACCEPTED"
    if profile == "exact":
        chosen = "pixel_edge" if pixel_accepted else None
    elif profile == "native-evidence":
        chosen = "native" if native_accepted else None
    else:
        chosen = "pixel_edge" if pixel_accepted else ("native" if native_accepted else None)
    if chosen is not None:
        result["decision"] = chosen.upper()
        result["selected"] = {
            "producer": chosen,
            "geometry_digest": result["candidates"][chosen]["geometry_digest"],
        }
        return result
    for producer in ("pixel_edge", "native"):
        candidate = result["candidates"].get(producer)
        if candidate is not None:
            result["reasons"].append({"producer": producer, "code": candidate["code"]})
    return result
