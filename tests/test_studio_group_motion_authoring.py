"""Independent CI regression matrix for Studio Group Motion authoring (R4-001).

The tests exercise the frozen ``preview-create-group-track`` command contract
(``group-motion-authoring@0.1``) through the in-process ``Studio`` surface and
the ``MotionEvaluator``/``SVGRenderer`` pair. They intentionally avoid the
implementation line's HTTP-level tests in ``test_studio_group_authoring.py``
and cover the R4-001 matrix: Track creation, numeric constraints, Revision
guarantees, preview/accept behavior, and Demo 001 determinism.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from svm.evaluator import DocumentError, Quality
from svm.motion import MotionEvaluator
from svm.proposals import ProposalConflictError
from svm.renderers import SVGRenderer, SVGRenderOptions
from svm.studio import Studio

ROOT = Path(__file__).resolve().parents[1]
DEMO_001_DIR = ROOT / "demo" / "001-group-motion"
DEMO_001_SCENE = DEMO_001_DIR / "scene.svm.json"
DEMO_001_FRAMES = DEMO_001_DIR / "frames"
SPEC_31_EXAMPLE = ROOT / "examples" / "023-group-transform-motion.svm.json"
CREATE_ACTION = "preview-create-group-track"
CHANNELS = ("translate.x", "translate.y", "rotation_degrees", "scale")
ACCEPTED_FIELDS = (
    "document",
    "svg",
    "revision",
    "undo",
    "redo",
    "groupTrackTargets",
)
DEMO_VIEW_BOX = (-2.0, -1.125, 4.0, 2.25)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _signal_group_id(document: dict[str, Any]) -> str:
    return next(
        group["id"] for group in document["groups"] if "entity:signal-left" in group["members"]
    )


def _group_fixture(
    *, ticks_per_second: int | None = 24, transform: dict[str, Any] | None = None
) -> tuple[dict[str, Any], str]:
    """One transformed Group with no Tracks yet, based on the Spec 31 example."""
    document = _load(SPEC_31_EXAMPLE)
    document["animation"]["content"] = []
    if ticks_per_second is None:
        document["animation"].pop("timebase", None)
    else:
        document["animation"]["timebase"] = {"ticks_per_second": ticks_per_second}
    if transform is not None:
        document["groups"][0]["transform"] = transform
    return document, document["groups"][0]["id"]


def _accepted_track(document: dict[str, Any], track_id: str) -> dict[str, Any]:
    return next(track for track in document["animation"]["content"] if track["id"] == track_id)


class StudioGroupMotionAuthoringTest(unittest.TestCase):
    def setUp(self) -> None:
        self.studio = Studio()

    def act(self, action: str, **fields: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"action": action, "revision": self.studio.head}
        payload.update(fields)
        return self.studio.action(payload)

    def open_document(self, document: dict[str, Any]) -> dict[str, Any]:
        return self.act("open", document=document)

    def create_track(self, group_id: str, property_name: str, **fields: Any) -> dict[str, Any]:
        return self.act(CREATE_ACTION, group_id=group_id, property=property_name, **fields)

    def assert_rejected(
        self,
        errors: tuple[type[BaseException], ...],
        revisions: int,
        action: str,
        **fields: Any,
    ) -> None:
        """A rejected request must leave the accepted snapshot and the DAG intact."""
        before = self.studio.state(0)
        with self.assertRaises(errors):
            self.act(action, **fields)
        after = self.studio.state(0)
        self.assertEqual(after, before)
        self.assertEqual(len(self.studio.store.revisions), revisions)

    def assert_accepted_fields(self, state: dict[str, Any], expected: dict[str, Any]) -> None:
        for field in ACCEPTED_FIELDS:
            self.assertEqual(state[field], expected[field], field)

    # ------------------------------------------------------------------
    # Matrix 1: Track creation
    # ------------------------------------------------------------------

    def test_four_channels_author_tracks_with_explicit_values(self) -> None:
        document, group_id = _group_fixture(ticks_per_second=30)
        self.open_document(document)
        explicit = {
            "translate.x": 0.5,
            "translate.y": -0.75,
            "rotation_degrees": -90,
            "scale": 2.5,
        }
        base_revision = self.studio.head
        for channel, value in explicit.items():
            with self.subTest(channel=channel):
                pending = self.create_track(group_id, channel, value=value, tick=17)
                preview = pending["preview"]
                self.assertEqual(preview["kind"], "group-track-create")
                self.assertEqual(preview["group_id"], group_id)
                self.assertEqual(preview["property"], channel)
                self.assertEqual(preview["value"], value)
                self.assertEqual(preview["interpolation"], "linear")
                self.assertTrue(preview["track"].startswith("track:"))
                self.assertTrue(preview["keyframe"].startswith("keyframe:"))
                self.assertEqual(pending["tick"], 17)
                self.assertEqual(
                    pending["groupTrackTargets"][group_id][channel]["track"],
                    None,
                )
                accepted = self.act("accept-preview", preview=preview["id"], tick=17)
                self.assertNotEqual(accepted["revision"], base_revision)
                track = _accepted_track(accepted["document"], preview["track"])
                self.assertEqual(track["target"], {"group": group_id, "property": channel})
                self.assertEqual(track["value_type"], "number")
                self.assertEqual(track["interpolation"], "linear")
                self.assertEqual(
                    track["keyframes"],
                    [{"id": preview["keyframe"], "tick": 0, "value": value}],
                )
                self.assertEqual(
                    accepted["document"]["animation"]["timebase"],
                    {"ticks_per_second": 30},
                )
                self.assertEqual(
                    accepted["groupTrackTargets"][group_id][channel]["track"],
                    preview["track"],
                )
        self.assertEqual(len(accepted["document"]["animation"]["content"]), len(explicit))
        # Four accepted creations from one base produce exactly five revisions.
        self.assertEqual(len(self.studio.store.revisions), 1 + len(explicit))

    def test_initial_values_default_to_static_transform_components(self) -> None:
        transform = {
            "translate": [0.15, -0.25],
            "rotation_degrees": 12,
            "scale": 1.25,
            "origin": [0, 0],
        }
        document, group_id = _group_fixture(transform=transform)
        self.open_document(document)
        defaults = {
            "translate.x": 0.15,
            "translate.y": -0.25,
            "rotation_degrees": 12,
            "scale": 1.25,
        }
        for channel, value in defaults.items():
            with self.subTest(channel=channel):
                preview = self.create_track(group_id, channel)["preview"]
                self.assertEqual(preview["value"], value)
                accepted = self.act("accept-preview", preview=preview["id"])
                track = _accepted_track(accepted["document"], preview["track"])
                self.assertEqual(track["keyframes"][0]["value"], value)
        self.assertEqual(len(self.studio.store.revisions), 1 + len(defaults))

    def test_missing_group_request_is_rejected(self) -> None:
        document, _ = _group_fixture()
        self.open_document(document)
        self.assert_rejected(
            (DocumentError,), 1, CREATE_ACTION, group_id="group:missing", property="translate.x"
        )
        self.assert_rejected(
            (DocumentError,),
            1,
            CREATE_ACTION,
            group_id=None,
            property="translate.x",
        )
        self.assert_rejected((DocumentError,), 1, CREATE_ACTION, group_id=3, property="translate.x")

    def test_group_without_transform_is_rejected_and_unlisted(self) -> None:
        document, group_id = _group_fixture()
        del document["groups"][0]["transform"]
        base = self.open_document(document)
        self.assertEqual(base["groupTrackTargets"], {})
        self.assert_rejected(
            (DocumentError,), 1, CREATE_ACTION, group_id=group_id, property="translate.x"
        )

    def test_duplicate_target_requests_are_rejected(self) -> None:
        document = _load(DEMO_001_SCENE)
        group_id = _signal_group_id(document)
        base = self.open_document(document)
        occupied = ("translate.y", "rotation_degrees", "scale")
        for channel in occupied:
            self.assert_rejected(
                (DocumentError,), 1, CREATE_ACTION, group_id=group_id, property=channel
            )
        self.assertEqual(
            base["groupTrackTargets"][group_id]["translate.x"], {"track": None, "value": 0}
        )
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        accepted = self.act("accept-preview", preview=preview["id"])
        self.assertEqual(len(self.studio.store.revisions), 2)
        self.assertEqual(
            accepted["groupTrackTargets"][group_id]["translate.x"]["track"], preview["track"]
        )
        # The freshly created target is now occupied as well.
        self.assert_rejected(
            (DocumentError,),
            2,
            CREATE_ACTION,
            group_id=group_id,
            property="translate.x",
        )

    def test_timebase_comes_from_the_document(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        # Client-side identity, keyframe, tick, and timebase overrides are closed.
        for forbidden in (
            {"track": "track:client"},
            {"keyframe": "keyframe:client"},
            {"timebase": {"ticks_per_second": 30}},
            {"ticks_per_second": 30},
            {"initial_tick": 5},
        ):
            self.assert_rejected(
                (ValueError,),
                1,
                CREATE_ACTION,
                group_id=group_id,
                property="translate.x",
                **forbidden,
            )
        # A Document without any timebase falls back to 24 ticks/s.
        unbased, unbased_group = _group_fixture(ticks_per_second=None)
        self.open_document(unbased)
        preview = self.create_track(unbased_group, "translate.x")["preview"]
        accepted = self.act("accept-preview", preview=preview["id"])
        self.assertEqual(accepted["document"]["animation"]["timebase"], {"ticks_per_second": 24})
        # An invalid Document timebase is rejected when the project is opened.
        invalid, invalid_group = _group_fixture()
        invalid["animation"]["timebase"] = {"ticks_per_second": 0}
        with self.assertRaises(ValueError):
            self.open_document(invalid)
        self.assertEqual(len(self.studio.store.revisions), 2)

    def test_playhead_tick_does_not_move_the_initial_keyframe(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        pending = self.create_track(group_id, "translate.x", value=0.25, tick=144)
        self.assertEqual(pending["tick"], 144)
        accepted = self.act("accept-preview", preview=pending["preview"]["id"], tick=144)
        track = _accepted_track(accepted["document"], pending["preview"]["track"])
        self.assertEqual([keyframe["tick"] for keyframe in track["keyframes"]], [0])
        self.assert_rejected(
            (ValueError,),
            2,
            CREATE_ACTION,
            group_id=group_id,
            property="translate.y",
            tick=True,
        )
        self.assert_rejected(
            (ValueError,),
            2,
            CREATE_ACTION,
            group_id=group_id,
            property="translate.y",
            tick=-1,
        )

    # ------------------------------------------------------------------
    # Matrix 2: Numeric constraints
    # ------------------------------------------------------------------

    def test_scale_must_be_strictly_positive(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        for value in (0, -0.001, -1e9):
            with self.subTest(value=value):
                self.assert_rejected(
                    (DocumentError,),
                    1,
                    CREATE_ACTION,
                    group_id=group_id,
                    property="scale",
                    value=value,
                )
        self.assertEqual(
            self.studio.state(0)["groupTrackTargets"][group_id]["scale"],
            {"track": None, "value": 1},
        )

    def test_non_finite_values_are_rejected(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                self.assert_rejected(
                    (DocumentError,),
                    1,
                    CREATE_ACTION,
                    group_id=group_id,
                    property="translate.x",
                    value=value,
                )

    def test_non_numeric_values_are_rejected(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        for value in ("0.25", True, None, [0.25]):
            with self.subTest(value=value):
                self.assert_rejected(
                    (DocumentError,),
                    1,
                    CREATE_ACTION,
                    group_id=group_id,
                    property="translate.x",
                    value=value,
                )

    def test_extreme_finite_rotation_values_are_accepted(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        for value in (1e15, -1e15, 720.5):
            with self.subTest(value=value):
                preview = self.create_track(group_id, "rotation_degrees", value=value)["preview"]
                self.assertEqual(preview["value"], value)
                self.act("clear-preview", preview=preview["id"])
        kept = self.create_track(group_id, "rotation_degrees", value=-1e15)["preview"]
        accepted = self.act("accept-preview", preview=kept["id"])
        track = _accepted_track(accepted["document"], kept["track"])
        self.assertEqual(track["keyframes"][0]["value"], -1e15)
        self.assertEqual(len(self.studio.store.revisions), 2)

    # ------------------------------------------------------------------
    # Matrix 3: Revision guarantees
    # ------------------------------------------------------------------

    def test_acceptance_appends_exactly_one_child_revision(self) -> None:
        document, group_id = _group_fixture()
        base = self.open_document(document)
        base_revision = base["revision"]
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        accepted = self.act("accept-preview", preview=preview["id"])
        child = self.studio.store.revisions[accepted["revision"]]
        self.assertEqual(child.parent_ids, (base_revision,))
        self.assertEqual(set(self.studio.store.revisions), {base_revision, accepted["revision"]})
        self.assertEqual(self.studio.store.get_document(base_revision), base["document"])

    def test_rejected_requests_never_write_revisions(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        self.assert_rejected(
            (DocumentError,),
            1,
            CREATE_ACTION,
            group_id=group_id,
            property="scale",
            value=0,
        )
        self.assert_rejected(
            (DocumentError,), 1, CREATE_ACTION, group_id="group:missing", property="scale"
        )
        self.assert_rejected(
            (ProposalConflictError,),
            1,
            CREATE_ACTION,
            group_id=group_id,
            property="scale",
            revision="revision:stale",
        )
        self.assert_rejected(
            (ProposalConflictError,), 1, "accept-preview", preview="preview:studio:unknown"
        )
        self.assert_rejected((DocumentError,), 1, "accept-preview", preview=None)
        self.assert_rejected(
            (ValueError,), 1, CREATE_ACTION, group_id=group_id, property="scale", tick=-3
        )
        self.assert_rejected(
            (ValueError,),
            1,
            CREATE_ACTION,
            group_id=group_id,
            property="scale",
            revision=True,
        )
        self.act("clear-preview", preview=preview["id"])

    def test_stale_revision_requests_are_rejected(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        stale_revision = self.studio.head
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        self.act("accept-preview", preview=preview["id"])
        self.assert_rejected(
            (ProposalConflictError,),
            2,
            CREATE_ACTION,
            group_id=group_id,
            property="scale",
            revision=stale_revision,
        )

    def test_consumed_and_unknown_previews_are_rejected(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        accepted = self.act("accept-preview", preview=preview["id"])
        self.assertEqual(len(self.studio.store.revisions), 2)
        # Repeating the acceptance of an already consumed candidate fails.
        self.assert_rejected((ProposalConflictError,), 2, "accept-preview", preview=preview["id"])
        self.assert_rejected(
            (ProposalConflictError,),
            2,
            "accept-preview",
            preview="preview:studio:unknown",
        )
        self.assertEqual(accepted["revision"], self.studio.head)

    def test_undo_redo_round_trip_restores_both_states(self) -> None:
        document, group_id = _group_fixture()
        base = self.open_document(document)
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        accepted = self.act("accept-preview", preview=preview["id"])

        undone = self.act("undo")
        self.assertEqual(undone["revision"], base["revision"])
        self.assert_accepted_fields(undone, {**base, "undo": False, "redo": True})
        self.assertIsNone(undone["preview"])
        self.assertEqual(len(self.studio.store.revisions), 2)

        redone = self.act("redo")
        self.assertEqual(redone["revision"], accepted["revision"])
        self.assert_accepted_fields(redone, accepted)
        self.assertFalse(redone["redo"])

    # ------------------------------------------------------------------
    # Matrix 4: Preview and acceptance
    # ------------------------------------------------------------------

    def test_preview_does_not_touch_the_accepted_state(self) -> None:
        document, group_id = _group_fixture()
        base = self.open_document(document)
        pending = self.create_track(group_id, "translate.x", value=0.25, tick=48)
        self.assert_accepted_fields(pending, base)
        self.assertEqual(len(self.studio.store.revisions), 1)
        preview = pending["preview"]
        self.assertTrue(preview["id"].startswith("preview:studio:"))
        self.assertNotEqual(preview["svg"], pending["svg"])
        # The playhead can resample the pending candidate without changing it.
        self.assertEqual(self.studio.state(96)["preview"]["id"], preview["id"])

    def test_cancel_keeps_the_document_intact(self) -> None:
        document, group_id = _group_fixture()
        base = self.open_document(document)
        preview = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        # An ordinary group-track candidate requires its identity to be cancelled.
        self.assert_rejected((DocumentError,), 1, "clear-preview")
        self.assert_rejected(
            (ProposalConflictError,), 1, "clear-preview", preview="preview:studio:other"
        )
        cancelled = self.act("clear-preview", preview=preview["id"])
        self.assert_accepted_fields(cancelled, base)
        self.assertIsNone(cancelled["preview"])
        self.assertEqual(len(self.studio.store.revisions), 1)
        # The consumed candidate cannot be cancelled or accepted again.
        self.assert_rejected((ProposalConflictError,), 1, "clear-preview", preview=preview["id"])
        self.assert_rejected((ProposalConflictError,), 1, "accept-preview", preview=preview["id"])

    def test_accept_consumes_only_the_specified_candidate(self) -> None:
        document, group_id = _group_fixture()
        self.open_document(document)
        first = self.create_track(group_id, "translate.x", value=0.25)["preview"]
        second = self.create_track(group_id, "translate.x", value=-0.4)["preview"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["track"], second["track"])
        # Accepting the replaced candidate must not write anything.
        self.assert_rejected((ProposalConflictError,), 1, "accept-preview", preview=first["id"])
        accepted = self.act("accept-preview", preview=second["id"])
        track = _accepted_track(accepted["document"], second["track"])
        self.assertEqual(track["keyframes"][0]["value"], -0.4)
        self.assertEqual(len(self.studio.store.revisions), 2)
        self.assert_rejected((ProposalConflictError,), 2, "accept-preview", preview=second["id"])


class Demo001DeterminismTest(unittest.TestCase):
    """Matrix 5: fixed-tick FINAL renders of Demo 001 are byte-stable."""

    @staticmethod
    def _render(document: dict[str, Any], tick: int) -> str:
        renderer = SVGRenderer(SVGRenderOptions(width=960, height=540, view_box=DEMO_VIEW_BOX))
        scene = MotionEvaluator(document).evaluate(tick, Quality.FINAL).scene
        return renderer.render(scene)

    def test_fixed_tick_final_renders_survive_save_and_reload(self) -> None:
        document = _load(DEMO_001_SCENE)
        ticks = (0, 24, 72, 144)
        first = {
            tick: hashlib.sha256(self._render(document, tick).encode("utf-8")).hexdigest()
            for tick in ticks
        }
        with tempfile.TemporaryDirectory() as scratch:
            saved = Path(scratch) / "demo-001.svm.json"
            saved.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
            reopened = json.loads(saved.read_text(encoding="utf-8"))
        second = {
            tick: hashlib.sha256(self._render(reopened, tick).encode("utf-8")).hexdigest()
            for tick in ticks
        }
        self.assertEqual(first, second)
        for tick in ticks:
            with self.subTest(tick=tick):
                rendered = self._render(document, tick)
                self.assertIn('data-svm-quality="FINAL"', rendered)
                committed = (DEMO_001_FRAMES / f"frame-{tick:04d}.svg").read_bytes()
                self.assertEqual(rendered.encode("utf-8"), committed)

    def test_studio_reopen_reproduces_the_same_accepted_frames(self) -> None:
        document = _load(DEMO_001_SCENE)
        first = Studio()
        base = first.action({"action": "open", "revision": first.head, "document": document})
        saved = json.loads(json.dumps(base["document"]))
        second = Studio()
        reopened = second.action({"action": "open", "revision": second.head, "document": saved})
        self.assertEqual(reopened["revision"], base["revision"])
        for tick in (0, 96, 144):
            with self.subTest(tick=tick):
                self.assertEqual(first.state(tick)["svg"], second.state(tick)["svg"])


if __name__ == "__main__":
    unittest.main()
