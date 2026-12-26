"""A-014 contour producers extracted from A-011. No material or document I/O."""

from __future__ import annotations

from typing import Any

from prototype.mask_geometry import mask_geometry as mg
from svm.backends.geometry import GeometryBackendError
from svm.backends.polygon_set import canonicalize_polygon_set

CHAIN_APPROX = "simple"


class ProducerError(RuntimeError):
    pass


def validate_mask(mask: Any) -> None:
    _, np = mg._opencv()
    if (
        not isinstance(mask, np.ndarray)
        or np.ma.isMaskedArray(mask)
        or mask.ndim != 2
        or 0 in mask.shape
        or mask.dtype != np.uint8
    ):
        raise ProducerError("INVALID_MASK: nonempty 2D uint8 required")
    if not bool(np.all((mask == 0) | (mask == 255))):
        raise ProducerError("NON_BINARY_MASK: samples must be 0 or 255")


def native_geometry(mask: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Extract a polygon_set with OpenCV ``findContours(RETR_TREE)``.

    Contour points are boundary-pixel centers, so the resulting area is the
    pixel-center polygon area, not the pixel-square support area.
    """
    validate_mask(mask)
    cv2, np = mg._opencv()
    foreground = int(np.count_nonzero(mask == 255))
    if foreground == 0:
        raise ProducerError("EMPTY_MASK")
    contours, hierarchy = cv2.findContours(mask.copy(), cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None or not contours:
        raise ProducerError("NATIVE_NO_CONTOURS")
    tree = hierarchy[0]
    depths = [_depth(index, tree) for index in range(len(contours))]
    raw_polygons: list[dict[str, Any]] = []
    skipped_polygons = 0
    skipped_holes = 0
    for index, contour in enumerate(contours):
        if depths[index] % 2 != 0:
            continue
        exterior = contour.reshape(-1, 2).tolist()
        if len(exterior) < 3 or mg._ring_area((*exterior, exterior[0])) <= 0:
            skipped_polygons += 1
            continue
        holes = []
        degenerate_hole = False
        for child in _children(index, tree):
            if depths[child] != depths[index] + 1:
                continue
            hole = contours[child].reshape(-1, 2).tolist()
            if len(hole) < 3 or mg._ring_area((*hole, hole[0])) <= 0:
                skipped_holes += 1
                degenerate_hole = True
                continue
            holes.append(hole)
        if degenerate_hole:
            skipped_polygons += 1
            continue
        raw_polygons.append({"exterior": exterior, "holes": holes})
    polygons: list[dict[str, Any]] = []
    for polygon in raw_polygons:
        try:
            canonical = canonicalize_polygon_set([polygon])
        except GeometryBackendError:
            skipped_polygons += 1
            continue
        polygons.append(canonical["polygons"][0])
    if not polygons:
        raise ProducerError("NATIVE_DEGENERATE_CONTOUR")
    try:
        geometry = canonicalize_polygon_set(polygons)
    except GeometryBackendError as exc:
        raise ProducerError(f"NATIVE_CANONICALIZE_FAILED: {exc}") from exc
    meta = {
        "contour_count": len(contours),
        "exterior_count": sum(1 for depth in depths if depth % 2 == 0),
        "hole_count": sum(1 for depth in depths if depth % 2 == 1),
        "polygon_count": len(polygons),
        "hole_counts": [len(p["holes"]) for p in geometry["polygons"]],
        "max_depth": max(depths),
        "hierarchy_levels": max(depths) // 2 + 1,
        "foreground_pixels": foreground,
        "approx": CHAIN_APPROX,
        "skipped_polygons": skipped_polygons,
        "skipped_holes": skipped_holes,
    }
    return geometry, meta


def python_set_geometry(mask: Any, *, max_foreground: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Existing Python-set pixel-square boundary, with a safety guard."""
    validate_mask(mask)
    cv2, np = mg._opencv()
    foreground = int(np.count_nonzero(mask == 255))
    if type(max_foreground) is not int or max_foreground < 0:
        raise ProducerError("INVALID_FOREGROUND_LIMIT")
    if foreground > max_foreground:
        raise ProducerError(f"foreground {foreground} exceeds Python-set budget {max_foreground}")
    _, labels = cv2.connectedComponents(mask, connectivity=8, ltype=cv2.CV_32S)
    groups: dict[int, set[mg.Pixel]] = {}
    for y, x in zip(*np.nonzero(labels), strict=True):
        groups.setdefault(int(labels[y, x]), set()).add((int(x), int(y)))
    polygons = []
    for pixels in groups.values():
        rings = mg._boundary_rings(frozenset(pixels))
        exterior = max(rings, key=lambda ring: mg._ring_area((*ring, ring[0])))
        holes = [ring for ring in rings if ring != exterior]
        polygons.append({"exterior": exterior, "holes": holes})
    if not polygons:
        raise ProducerError("EMPTY_MASK")
    geometry = canonicalize_polygon_set(polygons)
    return geometry, {
        "polygon_count": len(polygons),
        "hole_counts": [len(p["holes"]) for p in geometry["polygons"]],
        "foreground_pixels": foreground,
        "component_count": len(groups),
    }


def _depth(index: int, hierarchy: Any) -> int:
    depth = 0
    parent = int(hierarchy[index][3])
    while parent != -1:
        depth += 1
        parent = int(hierarchy[parent][3])
    return depth


def _children(index: int, hierarchy: Any) -> list[int]:
    children = []
    child = int(hierarchy[index][2])
    while child != -1:
        children.append(child)
        child = int(hierarchy[child][0])
    return children
