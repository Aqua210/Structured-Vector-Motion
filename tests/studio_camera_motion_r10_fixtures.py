"""Camera demo working copies and Spec 34/50 safety fixtures for R10."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from svm import (
    AddKeyframeChange,
    CreateCameraTransformTrackChange,
    MotionEvaluator,
    RevisionStore,
    Transaction,
)

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo/003-camera-punch/scene.svm.json"
POP_DEMO = ROOT / "demo/004-real-pop-animation/scene.svm.json"
SPEC_EXAMPLE = ROOT / "examples/023-group-transform-motion.svm.json"
CHANNELS = ("position.x", "position.y", "rotation_degrees", "scale")
DEMO_TRACKS = dict(
    zip(
        CHANNELS,
        (
            "track:camera-position-x",
            "track:camera-position-y",
            "track:camera-rotation-degrees",
            "track:camera-scale",
        ),
        strict=True,
    )
)


def load(path: Path = DEMO) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def track_by_id(document: dict[str, Any], identity: str) -> dict[str, Any]:
    return next(row for row in document["animation"]["content"] if row["id"] == identity)


def camera_track(document: dict[str, Any], channel: str) -> dict[str, Any]:
    return next(
        row
        for row in document["animation"]["content"]
        if row["target"] == {"camera": "presentation", "property": channel}
    )


def camera_value(document: dict[str, Any], channel: str) -> int | float:
    camera = document["presentation"]["camera"]
    if channel.startswith("position."):
        return camera["position"][0 if channel.endswith("x") else 1]
    return camera[channel]


def without_camera_track(document: dict[str, Any], channel: str) -> dict[str, Any]:
    result = deepcopy(document)
    target = {"camera": "presentation", "property": channel}
    result["animation"]["content"] = [
        row for row in result["animation"]["content"] if row["target"] != target
    ]
    return result


def add_camera_track(
    document: dict[str, Any],
    channel: str,
    keys: tuple[tuple[int, int | float], ...],
    interpolation: str = "linear",
) -> str:
    identity = "track:r10-fixture-" + channel.replace(".", "-")
    timebase = document["animation"]["timebase"]["ticks_per_second"]
    changes = (
        CreateCameraTransformTrackChange(identity, channel, timebase, interpolation),
        *(
            AddKeyframeChange(identity, f"keyframe:r10-fixture-{channel}-{tick}", tick, value)
            for tick, value in keys
        ),
    )
    store = RevisionStore.create(document)
    assert store.head is not None
    revision = store.commit(store.head, Transaction("transaction:r10-fixture-" + channel, changes))
    document.clear()
    document.update(store.get_document(revision.revision_id))
    return identity


def with_deny(document: dict[str, Any], action: str, target: str) -> dict[str, Any]:
    result = deepcopy(document)
    result.setdefault("edit_permissions", []).append(
        {
            "id": "permission:r10-fixture-deny",
            "actor": "editor:studio",
            "effect": "deny",
            "actions": [action],
            "targets": [target],
        }
    )
    return result


def svg_camera_matrix(svg: str) -> tuple[float, ...]:
    root = ElementTree.fromstring(svg)
    assert root.get("data-svm-quality") == "FINAL"
    stack = next(node for node in root.iter() if node.get("data-svm-role") == "render-stack")
    transform = stack.attrib["transform"]
    assert transform.startswith("matrix(") and transform.endswith(")")
    return tuple(float(value) for value in transform[7:-1].split())


def expected_matrix(document: dict[str, Any], tick: int) -> tuple[float, ...]:
    sampled = MotionEvaluator(document).sample_document(tick)["presentation"]["camera"]
    x, y = sampled["position"]
    scale = sampled["scale"]
    radians = math.radians(-sampled["rotation_degrees"])
    a, b = scale * math.cos(radians), scale * math.sin(radians)
    c, d = -b, a
    return (a, b, c, d, -a * x - c * y, -b * x - d * y)


def observed_camera_document() -> dict[str, Any]:
    """Generate real verified provenance using the same S9C pipeline as Golden."""
    from test_observed_camera_tracks import author_camera, produce_compensated

    _, accepted = author_camera(produce_compensated())
    return accepted


@dataclass(frozen=True)
class CameraEdit:
    document: dict[str, Any]
    channel: str
    tick: int
    value: int | float

    @property
    def track(self) -> dict[str, Any]:
        return camera_track(self.document, self.channel)

    def replacement(self) -> dict[str, Any]:
        result = deepcopy(self.document)
        frame = next(
            frame
            for frame in camera_track(result, self.channel)["keyframes"]
            if frame["tick"] == self.tick
        )
        frame["value"] = self.value
        return result


def safety_base() -> dict[str, Any]:
    """Small Group-motion example with no initial Camera animation."""
    document = load(SPEC_EXAMPLE)
    document["presentation"]["camera"] = {"position": [0, 0], "rotation_degrees": 0, "scale": 1}
    return document


def scale_offset_overflow() -> CameraEdit:
    """Scale fits the matrix at tick 24 but overflows translation at tick 25."""
    document = safety_base()
    document["presentation"]["camera"]["position"] = [3, 0]
    add_camera_track(document, "rotation_degrees", ((0, 0), (24, 45), (25, 0)))
    add_camera_track(document, "scale", ((0, 1), (24, 1), (60, 1)))
    return CameraEdit(document, "scale", 24, 7e307)


def position_offset_overflow(channel: str = "position.x") -> CameraEdit:
    """Camera translation finite at edited tick, but offset overflows after."""
    document = safety_base()
    add_camera_track(document, "scale", ((0, 1), (24, 1), (25, 1e200)))
    add_camera_track(document, channel, ((0, 0), (24, 0), (60, 0)))
    return CameraEdit(document, channel, 24, 1e120)


def group_combination_overflow() -> CameraEdit:
    """The Camera and Group matrices separately remain finite, their product does not."""
    document = safety_base()
    group = next(row for row in document["groups"] if row.get("transform") is not None)
    scale = next(
        row
        for row in document["animation"]["content"]
        if row["target"] == {"group": group["id"], "property": "scale"}
    )
    scale["keyframes"] = [
        {"id": f"keyframe:r10-group-{tick}", "tick": tick, "value": value}
        for tick, value in ((0, 1), (24, 1), (25, 1e200))
    ]
    add_camera_track(document, "scale", ((0, 1), (24, 1), (60, 1)))
    return CameraEdit(document, "scale", 24, 1e120)


def rotation_offset_overflow() -> CameraEdit:
    """At 90 degrees the offsets are individually finite, a later 45° sample sums them."""
    document = safety_base()
    add_camera_track(document, "position.x", ((0, 0), (24, 0), (25, 1.5e308), (60, 1.5e308)))
    add_camera_track(document, "position.y", ((0, 0), (24, 0), (25, 1.5e308), (60, 1.5e308)))
    add_camera_track(document, "rotation_degrees", ((0, 0), (24, 0), (26, 0)))
    return CameraEdit(document, "rotation_degrees", 24, 90)


def empty_scene_interior_overflow() -> CameraEdit:
    """Every key endpoint fits, but the product of two interpolants diverges."""
    from svm.studio import _empty

    document = _empty()
    document["presentation"]["camera"] = {"position": [0, 0], "rotation_degrees": 0, "scale": 1}
    document["animation"] = {
        "semantics_version": "svm-motion@0.6",
        "timebase": {"ticks_per_second": 24},
        "content": [],
        "construction_scheduling_hints": [],
    }
    add_camera_track(document, "scale", ((0, 8e154), (100, 1)))
    add_camera_track(document, "position.x", ((0, 0), (100, 1)))
    return CameraEdit(document, "position.x", 100, 8e154)


def group_offset_rotation_overflow() -> CameraEdit:
    """Both individual matrices fit; rotating the Group's two offsets sums them."""
    document = safety_base()
    group = next(row for row in document["groups"] if row.get("transform") is not None)
    for channel in ("translate.x", "translate.y"):
        target = {"group": group["id"], "property": channel}
        translation = next(
            row for row in document["animation"]["content"] if row["target"] == target
        )
        translation["keyframes"] = [
            {"id": f"keyframe:r10-group-{channel}-{tick}", "tick": tick, "value": value}
            for tick, value in ((0, 0), (24, 0), (25, 1.5e308))
        ]
    add_camera_track(document, "rotation_degrees", ((0, 0), (24, 0), (26, 0)))
    return CameraEdit(document, "rotation_degrees", 24, 90)
