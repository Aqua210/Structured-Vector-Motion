"""R7 editable-key fixtures and a replay of the dispatch baseline's legacy API."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

import test_studio_group_keyframes_r6 as r6
import test_studio_group_motion_r5 as r5

from svm.motion import MotionEvaluator
from svm.phase1_demo import load_config, run_demo
from svm.studio import Studio

SPEC_TRACKS = {
    "translate.x": "track:group-translate-x",
    "translate.y": "track:group-translate-y",
    "rotation_degrees": "track:group-rotation",
    "scale": "track:group-scale",
}


@dataclass(frozen=True)
class ExistingKeyEdit:
    document: dict[str, Any]
    track: str
    tick: int
    value: int | float

    def fields(self) -> dict[str, Any]:
        return {"track": self.track, "tick": self.tick, "value": self.value}

    def with_replacement(self) -> dict[str, Any]:
        document = deepcopy(self.document)
        track = r6.track_by_id(document, self.track)
        frame = next(frame for frame in track["keyframes"] if frame["tick"] == self.tick)
        frame["value"] = self.value
        return document


def single_translation() -> ExistingKeyEdit:
    document = r5.load_document(r5.DEMO)
    track_id = "track:demo-1-translate-x"
    track = r6.track_by_id(document, track_id)
    track["keyframes"] = track["keyframes"][:1]
    return ExistingKeyEdit(document, track_id, 0, 0.25)


def spec_edit(channel: str, tick: int = 0) -> ExistingKeyEdit:
    new_values = {"translate.x": 7, "translate.y": -12, "rotation_degrees": 15, "scale": 1.25}
    return ExistingKeyEdit(
        r5.load_document(r5.SPEC_EXAMPLE), SPEC_TRACKS[channel], tick, new_values[channel]
    )


def permission_denial(channel: str = "translate.y") -> ExistingKeyEdit:
    case = spec_edit(channel, 24)
    case.document["edit_permissions"].append(
        {
            "id": "permission:r7-deny-value-edit",
            "actor": "editor:studio",
            "effect": "deny",
            "actions": ["set_keyframe_value"],
            "targets": [case.track],
        }
    )
    return case


def scale_overflow() -> ExistingKeyEdit:
    document, track_id = r6.scale_counterexample()
    track = r6.track_by_id(document, track_id)
    track["keyframes"].insert(1, {"id": "keyframe:r7-scale-24", "tick": 24, "value": 1})
    return ExistingKeyEdit(document, track_id, 24, 7e307)


def rigid_overflow() -> ExistingKeyEdit:
    document, track_id = r6.translation_reopen_counterexample(interior=True)
    track = r6.track_by_id(document, track_id)
    track["keyframes"].insert(1, {"id": "keyframe:r7-translate-24", "tick": 24, "value": 0})
    return ExistingKeyEdit(document, track_id, 24, 1.6e308)


def camera_overflow() -> ExistingKeyEdit:
    case = spec_edit("translate.x", 24)
    case.document["animation"]["semantics_version"] = "svm-motion@0.6"
    case.document["presentation"]["camera"] = {
        "position": [0, 0],
        "rotation_degrees": 0,
        "scale": 1,
    }
    case.document["animation"]["content"].append(
        {
            "id": "track:r7-camera-scale",
            "target": {"camera": "presentation", "property": "scale"},
            "value_type": "number",
            "interpolation": "linear",
            "keyframes": [
                {"id": f"keyframe:r7-camera-{tick}", "tick": tick, "value": value}
                for tick, value in ((0, 1), (24, 1), (25, 1e200))
            ],
        }
    )
    return ExistingKeyEdit(case.document, case.track, case.tick, 1e120)


@contextmanager
def phase1_reference() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as folder:
        bundle = Path(folder) / "phase1"
        run_demo(r5.ROOT, load_config(r5.ROOT), bundle)
        yield bundle


def probe_baseline() -> None:
    """Record observed legacy responses without setting a gate for a new action."""
    studio = r6.StudioGroupKeyframesR6Test()
    studio.setUp()

    def record(label: str, action: str, tick: int, **fields: Any) -> dict[str, Any]:
        before = studio.snapshot(tick)
        status, body = studio.request(
            {"action": action, "revision": before[0]["revision"], "tick": tick, **fields}
        )
        after = studio.snapshot(tick)
        print(
            json.dumps(
                {
                    "case": label,
                    "action": action,
                    "status": status,
                    "same_revision": before[0]["revision"] == after[0]["revision"],
                    "same_document": before[0]["document"] == after[0]["document"],
                    "same_dag": before[2] == after[2],
                    "same_history": before[6] == after[6],
                    "same_candidate": before[7] is after[7],
                    "preview": bool(body.get("preview")),
                    "error": body.get("error"),
                },
                ensure_ascii=False,
            )
        )
        return body

    try:
        cases = (
            ("single translate at tick 0", single_translation()),
            *((f"Spec 31 {channel} at tick 0", spec_edit(channel)) for channel in SPEC_TRACKS),
            ("ordinary open with exact-track deny", permission_denial()),
            ("scale overflows at tick 25", scale_overflow()),
            ("rigid transform overflows at tick 25", rigid_overflow()),
            ("Camera composition overflows at tick 25", camera_overflow()),
        )
        for label, case in cases:
            studio.action("open", document=case.document)
            candidate = record(label, "preview-keyframe", **case.fields()).get("preview")
            if candidate:
                record(label, "accept-preview", case.tick, preview=candidate["id"])
            studio.action("open", document=case.document)
            record(label, "track-keyframe", **case.fields())

        denied = permission_denial()
        studio.action("open", document=denied.document)
        # Stage a real anchored candidate, then restore Policy before accepting.
        with patch("svm.proposals.enforce_transaction_policies"):
            staged = studio.action("preview-keyframe", **denied.fields())["preview"]
        record(
            "accept with real exact-track deny", "accept-preview", denied.tick, preview=staged["id"]
        )

        for label, case in (
            ("scale", scale_overflow()),
            ("rigid", rigid_overflow()),
            ("camera", camera_overflow()),
        ):
            studio.action("open", document=case.document)
            baseline_status, _ = studio.request(tick=25)
            runtime = MotionEvaluator(case.with_replacement())
            edited_scene = runtime.evaluate(case.tick).scene
            edit_tick_renders = isinstance(Studio._render(edited_scene, studio.studio.box), str)
            later_scene = runtime.evaluate(25).scene
            try:
                Studio._render(later_scene, studio.studio.box)
            except ValueError:
                later_tick_renders = False
            else:
                later_tick_renders = True
            camera = later_scene.camera_transform
            offset = later_scene.entities[0].geometry["matrix"][4] if camera else 0
            print(
                json.dumps(
                    {
                        "fixture": label,
                        "baseline_tick_25_status": baseline_status,
                        "edit_tick_renders": edit_tick_renders,
                        "later_tick_renders": later_tick_renders,
                        "camera_offset_overflows": bool(
                            camera and camera[0] * offset == float("inf")
                        ),
                    }
                )
            )

        with phase1_reference() as bundle:
            studio.start_server(reference_bundle=bundle)
            opened = studio.action("recovery")
            track = next(
                track["id"]
                for track in opened["document"]["animation"]["content"]
                if track["target"].get("property") == "translate.x"
            )
            record("Phase 1 recorded translation", "track-keyframe", 12, track=track, value=17)
            candidate = record(
                "Phase 1 recorded translation", "preview-keyframe", 12, track=track, value=17
            )["preview"]
            record("Phase 1 recorded translation", "accept-preview", 12, preview=candidate["id"])
    finally:
        studio.doCleanups()


if __name__ == "__main__":
    probe_baseline()
