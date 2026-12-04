"""R5-004 independent Studio Group Motion hardening tests.

Contract: ``docs/technical/group-motion-authoring-r1-frozen.md`` §7 as signed
off by the planning line in commit ``4c68db05a8716be4086baee6d8ccb4811da8e661``
(frozen ``group-motion-authoring@0.1`` R1 + R5-002 supplement). The tests run
against the normal Studio HTTP seam and encode the acceptance table:

- U1  Undo/Redo prepare-then-publish: evaluation or render failure keeps head,
      Document, DAG, history, Runtime and pending candidates untouched, and a
      retry after removing the fault still checks out the same Revision.
- S3  A known unrenderable scale range (7e307 on the Demo 001 Signal Group
      fixture) is rejected with 400 before preview acceptance, preserving the
      project and any active preview.
- S2  A normal scale (2.5) previews, accepts, samples at several ticks and
      round-trips through save/reopen with a fixed viewBox and byte-identical
      FINAL SVG output.
- P1/P2  Public ``open`` returns 400 for documents denying either
      ``create_group_transform_track`` or ``add_keyframe`` (both stay outside
      the frozen public schema) without touching the active project.
- P3  ``create_group_transform_track`` denial through the registered Change
      intent + Proposal Policy injection fixture, separately at the preview
      and accept entries.
- P4  ``add_keyframe`` denial through the real Core policy on a runtime-valid
      snapshot that bypasses the public schema, separately at the preview and
      direct-accept entries.
- P5  Stale head/preview identifiers stay 409 and malformed ones stay 400.
- M1/M2  Studio ``move`` submits only normalized-changed axes: single axis
      produces one real Change, two axes share one Transaction and one child
      Revision, zero axes return 200 without writes.
- T1  The R1 four-channel tick-0 first-frame atomic commit, anchored accept,
      save/reopen and FINAL export keep working on the same fixtures.

The four R5 defects were reproduced independently on the 0ab30d6 candidate
(head switched on failed undo, 7e307 accepted then unrenderable, no-op axis
moves rejected). The U1/S3/M1/M2 cases below are therefore contract tests that
stay red until the practice line's R5 hardening candidate lands.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from unittest.mock import patch
from xml.etree import ElementTree

from svm import (
    AddKeyframeChange,
    CreateGroupTransformTrackChange,
    Quality,
    SetKeyframeValueChange,
    SetOperationParameterChange,
)
from svm.change_authority import resolve_transaction_intents
from svm.policies import PolicyEnforcementError
from svm.studio import Studio, _digest, create_server

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo/001-group-motion/scene.svm.json"
SPEC_EXAMPLE = ROOT / "examples/023-group-transform-motion.svm.json"
CREATE = "preview-create-group-track"
CHANNELS = ("translate.x", "translate.y", "rotation_degrees", "scale")
RENDER_FAULT = ValueError("render fixture fails")
EVALUATION_FAULT = ValueError("evaluation fixture fails")


def load_document(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def signal_scale_document() -> tuple[dict[str, Any], str]:
    """Demo 001 with the §7.3 reproduction shape.

    The Signal Group origin becomes [3, 0], its scale track is removed and the
    rotation track holds 0 degrees at tick 0 and 45 degrees from tick 18 on,
    so a constant scale of 7e307 renders at tick 24 but overflows the group
    matrix at tick 0.
    """

    document = load_document(DEMO)
    group = next(g for g in document["groups"] if "entity:signal-left" in g["members"])
    group["transform"]["origin"] = [3, 0]
    document["animation"]["content"] = [
        track
        for track in document["animation"]["content"]
        if not (
            track["target"].get("group") == group["id"]
            and track["target"]["property"] in {"rotation_degrees", "scale"}
        )
    ]
    rotation = {
        "id": "track:fixture-signal-rotation",
        "target": {"group": group["id"], "property": "rotation_degrees"},
        "value_type": "number",
        "interpolation": "linear",
        "keyframes": [
            {"id": "keyframe:fixture-rotation-0", "tick": 0, "value": 0},
            {"id": "keyframe:fixture-rotation-18", "tick": 18, "value": 45},
            {"id": "keyframe:fixture-rotation-60", "tick": 60, "value": 45},
            {"id": "keyframe:fixture-rotation-144", "tick": 144, "value": 45},
        ],
    }
    document["animation"]["content"].append(rotation)
    return document, group["id"]


def deny_document(action: str) -> dict[str, Any]:
    document = load_document(DEMO)
    document["edit_permissions"] = [
        {
            "id": "permission:fixture-deny",
            "actor": "editor:studio",
            "effect": "deny",
            "actions": [action],
            "targets": ["*"],
        }
    ]
    return document


class StudioGroupMotionR5Test(unittest.TestCase):
    def setUp(self) -> None:
        self.server = create_server(port=0)
        self.studio = self.server.RequestHandlerClass.studio
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(
        self, payload: dict[str, Any] | None, *, tick: int = 0
    ) -> tuple[int, dict[str, Any]]:
        connection = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            if payload is None:
                connection.request("GET", f"/api/state?tick={tick}")
            else:
                connection.request(
                    "POST",
                    "/api/action",
                    json.dumps(payload),
                    {"Content-Type": "application/json", "X-SVM-Editor-Request": "1"},
                )
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def action(self, action: str, *, status: int = 200, **fields: Any) -> dict[str, Any]:
        actual, state = self.request({"action": action, "revision": self.studio.head, **fields})
        self.assertEqual(actual, status, state.get("error", action))
        if status != 200:
            self.assertIsInstance(state.get("error"), str)
        return state

    def state(self, tick: int = 0) -> dict[str, Any]:
        status, state = self.request(None, tick=tick)
        self.assertEqual(status, 200)
        return state

    def open_document(
        self, document: dict[str, Any], *, bypass_schema: bool = False
    ) -> dict[str, Any]:
        if bypass_schema:
            with patch("svm.studio._validate_schema"):
                return self.action("open", document=document)
        return self.action("open", document=document)

    def revision_shape(self) -> dict[str, Any]:
        return {
            revision_id: revision.parent_ids
            for revision_id, revision in self.studio.store.revisions.items()
        }

    def assert_project_unchanged(self, snapshot: dict[str, Any], revisions: dict[str, Any]) -> None:
        current = self.state(snapshot["tick"])
        self.assertEqual(current, snapshot)
        self.assertEqual(self.revision_shape(), revisions)
        self.assertEqual(self.studio.store.get_document(self.studio.head), snapshot["document"])

    # ------------------------------------------------------------------
    # U1: Undo/Redo prepare-then-publish atomicity
    # ------------------------------------------------------------------

    def accepted_signal_child(self) -> tuple[dict[str, Any], str, str]:
        """Open the scale fixture, accept one ordinary track, return snapshots."""

        document, group_id = signal_scale_document()
        self.open_document(document)
        base = self.state(24)
        preview = self.action(
            CREATE, tick=24, group_id=group_id, property="translate.x", value=0.25
        )["preview"]
        accepted = self.action("accept-preview", tick=24, preview=preview["id"])
        return base, group_id, accepted["revision"]

    FAULTS = {
        "render": lambda: patch.object(Studio, "_render", side_effect=RENDER_FAULT),
        "evaluation": lambda: patch(
            "svm.motion.MotionEvaluator.evaluate", side_effect=EVALUATION_FAULT
        ),
    }

    def test_undo_failure_preserves_everything_and_retries(self) -> None:
        base, group_id, child = self.accepted_signal_child()
        for name, fault in self.FAULTS.items():
            with self.subTest(fault=name):
                pending = self.action(CREATE, group_id=group_id, property="scale")["preview"]
                snapshot = self.state(24)
                revisions = self.revision_shape()
                with fault():
                    self.action("undo", tick=24, status=400)
                self.assert_project_unchanged(snapshot, revisions)
                self.assertEqual(self.state(24)["preview"]["id"], pending["id"])
                # Removing the fault makes the very same request succeed.
                undone = self.action("undo", tick=24)
                self.assertEqual(undone["revision"], base["revision"])
                self.assertTrue(undone["redo"])
                self.assertIsNone(undone["preview"])
                redone = self.action("redo", tick=24)
                self.assertEqual(redone["revision"], child)
                # Back at the child for the next fault variant.
                self.assertEqual(self.state(24)["revision"], child)

    def test_redo_failure_preserves_everything_and_retries(self) -> None:
        base, group_id, child = self.accepted_signal_child()
        self.assertEqual(self.action("undo", tick=24)["revision"], base["revision"])
        for name, fault in self.FAULTS.items():
            with self.subTest(fault=name):
                pending = self.action(CREATE, group_id=group_id, property="scale")["preview"]
                snapshot = self.state(24)
                revisions = self.revision_shape()
                with fault():
                    self.action("redo", tick=24, status=400)
                self.assert_project_unchanged(snapshot, revisions)
                self.assertEqual(self.state(24)["preview"]["id"], pending["id"])
                self.assertTrue(self.state(24)["redo"])
                # Removing the fault retries onto the same existing Revision.
                redone = self.action("redo", tick=24)
                self.assertEqual(redone["revision"], child)
                self.assertIsNone(redone["preview"])
                # Back at the base for the next fault variant.
                self.assertEqual(self.action("undo", tick=24)["revision"], base["revision"])

    def test_pending_preview_stays_usable_after_failed_undo(self) -> None:
        base, group_id, child = self.accepted_signal_child()
        track = next(
            track
            for track in self.state(24)["document"]["animation"]["content"]
            if track["target"] == {"group": group_id, "property": "translate.y"}
        )
        key = track["keyframes"][1]
        anchored = self.action(
            "preview-keyframe", tick=key["tick"], track=track["id"], value=key["value"] + 0.05
        )["preview"]
        snapshot = self.state(key["tick"])
        revisions = self.revision_shape()
        with patch.object(Studio, "_render", side_effect=RENDER_FAULT):
            self.action("undo", tick=key["tick"], status=400)
        self.assert_project_unchanged(snapshot, revisions)
        self.assertEqual(self.state(key["tick"])["preview"]["id"], anchored["id"])
        # The surviving candidate is not merely displayed: it still accepts.
        accepted = self.action("accept-preview", tick=key["tick"], preview=anchored["id"])
        self.assertEqual(len(self.studio.store.revisions), 3)
        self.assertEqual(self.studio.store.revisions[accepted["revision"]].parent_ids, (child,))

    # ------------------------------------------------------------------
    # S3/S2: Scale full-range validation
    # ------------------------------------------------------------------

    def test_known_unrenderable_scale_is_rejected_before_writes(self) -> None:
        document, group_id = signal_scale_document()
        self.open_document(document)
        base = self.state(24)
        kept = self.action(CREATE, tick=24, group_id=group_id, property="translate.x", value=0.25)[
            "preview"
        ]
        snapshot = self.state(24)
        revisions = self.revision_shape()
        # §7.3: a scale that renders at the request tick but breaks tick 0 and
        # reopening must fail closed at the preview boundary.
        self.action(
            CREATE,
            tick=24,
            group_id=group_id,
            property="scale",
            value=7e307,
            status=400,
        )
        self.assert_project_unchanged(snapshot, revisions)
        self.assertEqual(self.state(24)["preview"]["id"], kept["id"])
        self.assertFalse(
            any(
                track["target"].get("property") == "scale"
                for track in snapshot["document"]["animation"]["content"]
                if track["target"].get("group") == group_id
            )
        )
        # The rejection preserved the active candidate: it still accepts.
        accepted = self.action("accept-preview", tick=24, preview=kept["id"])
        self.assertEqual(len(self.studio.store.revisions), 2)
        self.assertEqual(
            self.studio.store.revisions[accepted["revision"]].parent_ids, (base["revision"],)
        )

    def test_normal_scale_samples_saves_and_reopens_with_fixed_view_box(self) -> None:
        document, group_id = signal_scale_document()
        self.open_document(document)
        preview = self.action(CREATE, tick=24, group_id=group_id, property="scale", value=2.5)[
            "preview"
        ]
        accepted = self.action("accept-preview", tick=24, preview=preview["id"])
        ticks = (0, 12, 24, 48)
        for tick in ticks:
            self.assertEqual(self.state(tick)["motionValues"][preview["track"]], 2.5)
        self.action("fit", tick=0)
        reference = {tick: self.state(tick) for tick in ticks}
        saved = json.loads(json.dumps(accepted["document"]))
        reopened = self.open_document(saved)
        self.assertEqual(reopened["document"], saved)
        self.action("fit", tick=0)
        for tick in ticks:
            current = self.state(tick)
            self.assertEqual(current["viewBox"], reference[tick]["viewBox"])
            self.assertEqual(current["svg"], reference[tick]["svg"])
            self.assertEqual(
                ElementTree.fromstring(current["svg"]).get("data-svm-quality"), Quality.FINAL
            )

    # ------------------------------------------------------------------
    # P1/P2/P3/P4/P5: permission evidence layering and stale conflicts
    # ------------------------------------------------------------------

    def test_public_open_rejects_both_deny_actions_and_preserves_the_active_project(self) -> None:
        document, group_id = signal_scale_document()
        self.open_document(document)
        pending = self.action(
            CREATE, tick=24, group_id=group_id, property="translate.x", value=0.25
        )["preview"]
        snapshot = self.state(24)
        revisions = self.revision_shape()
        for action in ("create_group_transform_track", "add_keyframe"):
            with self.subTest(action=action):
                # P1/P2: both words stay outside the frozen public schema, so
                # an ordinary ``open`` fails validation without any injection.
                status, body = self.request(
                    {
                        "action": "open",
                        "revision": self.studio.head,
                        "document": deny_document(action),
                    }
                )
                self.assertEqual(status, 400)
                self.assertIn("edit_permissions", body["error"])
                self.assert_project_unchanged(snapshot, revisions)
                self.assertEqual(self.state(24)["preview"]["id"], pending["id"])

    def test_group_track_policy_fixture_denies_preview_and_accept_separately(self) -> None:
        document = load_document(SPEC_EXAMPLE)
        document["animation"]["content"] = []
        group_id = document["groups"][0]["id"]
        self.open_document(document)
        base = self.state(24)

        def deny(document: dict[str, Any], actor: str, transaction: Any) -> None:
            intents = resolve_transaction_intents(transaction)
            self.assertIn(("create_group_transform_track", group_id, "scale"), intents)
            raise PolicyEnforcementError("policy fixture denies group track creation")

        # P3, preview entry: the registered intent is denied by the injected
        # Proposal Policy fixture during candidate validation.
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action(CREATE, tick=24, group_id=group_id, property="scale", status=403)
        self.assertEqual(self.state(24), base)
        self.assertEqual(self.revision_shape(), {base["revision"]: ()})
        self.assertIsNone(self.state(24)["preview"])

        # P3, accept entry: the prepared candidate is denied at acceptance.
        preview = self.action(CREATE, tick=24, group_id=group_id, property="scale")["preview"]
        snapshot = self.state(24)
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action("accept-preview", tick=24, preview=preview["id"], status=403)
        self.assertEqual(self.state(24), snapshot)
        self.assertEqual(self.revision_shape(), {base["revision"]: ()})
        self.action("accept-preview", tick=24, preview=preview["id"])
        self.assertEqual(len(self.studio.store.revisions), 2)

    def test_add_keyframe_real_policy_denies_preview_and_accept_separately(self) -> None:
        # P4: ``add_keyframe`` is Core-valid but outside the public schema, so
        # the runtime snapshot bypasses schema validation and the real policy
        # from ``edit_permissions`` does the rejecting. The preview denial uses the real policy.
        document = deny_document("add_keyframe")
        group_id = next(g["id"] for g in document["groups"] if "entity:signal-left" in g["members"])
        self.open_document(document, bypass_schema=True)
        base = self.state(24)
        revisions = self.revision_shape()
        # Preview entry: the group track candidate's first keyframe is denied.
        self.action(CREATE, tick=24, group_id=group_id, property="translate.x", status=403)
        self.assert_project_unchanged(base, revisions)
        self.assertIsNone(self.state(24)["preview"])
        # Isolate acceptance by preparing the ordinary candidate with
        # the policy seam temporarily allowed. Acceptance uses the real rule.
        with patch("svm.proposals.enforce_transaction_policies"):
            preview = self.action(CREATE, tick=24, group_id=group_id, property="translate.x")[
                "preview"
            ]
        pending = self.state(24)
        self.action("accept-preview", tick=24, preview=preview["id"], status=403)
        self.assert_project_unchanged(pending, revisions)

    def test_stale_head_and_preview_requests_are_conflict_errors(self) -> None:
        document, group_id = signal_scale_document()
        self.open_document(document)
        base = self.state(24)
        revisions = self.revision_shape()
        # P5: a well-formed but stale head is 409 regardless of the action.
        self.action(
            CREATE, status=409, revision="revision:stale", group_id=group_id, property="scale"
        )
        # A well-formed preview identifier stays 409 even with no pending
        # candidate, while a malformed identifier stays a plain 400.
        self.action("accept-preview", preview="preview:studio:unknown", status=409)
        self.action("clear-preview", preview="preview:studio:unknown", status=409)
        self.action("accept-preview", preview="", status=400)
        self.action("clear-preview", preview=17, status=400)
        self.assert_project_unchanged(base, revisions)
        # With a live candidate, every other identifier is stale.
        pending = self.action(CREATE, group_id=group_id, property="scale")["preview"]
        self.action("accept-preview", preview="preview:studio:other", status=409)
        self.action("clear-preview", preview="preview:studio:other", status=409)
        self.assertEqual(self.state(24)["preview"]["id"], pending["id"])
        self.assertEqual(self.revision_shape(), revisions)

    # ------------------------------------------------------------------
    # M1/M2: move axis deduplication
    # ------------------------------------------------------------------

    def captured_move(self, tick: int = 48, **fields: Any) -> tuple[dict[str, Any], Any]:
        with patch.object(self.studio.store, "commit", wraps=self.studio.store.commit) as commit:
            state = self.action("move", tick=tick, **fields)
        return state, commit

    def test_move_submits_only_changed_axes_at_a_recorded_keyframe_tick(self) -> None:
        # The default Studio project animates op:satellite; at tick 48 the
        # effective canvas position is exactly (400, 346).
        before = self.state(48)
        revisions = self.revision_shape()
        state, commit = self.captured_move(operation="op:satellite", x=400, y=346)
        commit.assert_not_called()
        self.assertEqual(state, before)
        self.assertEqual(self.revision_shape(), revisions)

        state, commit = self.captured_move(operation="op:satellite", x=510, y=346)
        commit.assert_called_once()
        base_revision, transaction = commit.call_args.args
        self.assertEqual(base_revision, before["revision"])
        self.assertEqual(
            transaction.changes,
            (SetKeyframeValueChange("track:satellite-cx", "keyframe:satellite-cx-48", 510),),
        )
        self.assertEqual(
            self.revision_shape(),
            {before["revision"]: (), state["revision"]: (before["revision"],)},
        )

        state, commit = self.captured_move(operation="op:satellite", x=510, y=400)
        commit.assert_called_once()
        self.assertEqual(
            commit.call_args.args[1].changes,
            (SetKeyframeValueChange("track:satellite-cy", "keyframe:satellite-cy-48", 400),),
        )

        state, commit = self.captured_move(operation="op:satellite", x=400, y=346)
        commit.assert_called_once()
        base_revision, transaction = commit.call_args.args
        # M2: both axes change inside one Transaction and one child Revision.
        self.assertEqual(
            transaction.changes,
            (
                SetKeyframeValueChange("track:satellite-cx", "keyframe:satellite-cx-48", 400),
                SetKeyframeValueChange("track:satellite-cy", "keyframe:satellite-cy-48", 346),
            ),
        )
        self.assertEqual(
            self.studio.store.revisions[state["revision"]].transaction_id,
            transaction.transaction_id,
        )
        self.assertEqual(len(self.revision_shape()), 4)

    def test_move_covers_unrecorded_ticks_and_static_parameters(self) -> None:
        # Inside the animated interval at tick 36 the effective position is
        # the sampled (515, 305.5); only the changed axis gets a new keyframe.
        state, commit = self.captured_move(tick=36, operation="op:satellite", x=600, y=305.5)
        commit.assert_called_once()
        self.assertEqual(
            commit.call_args.args[1].changes,
            (
                AddKeyframeChange(
                    "track:satellite-cx",
                    f"keyframe:studio-{_digest('track:satellite-cx', 36)}",
                    36,
                    600,
                ),
            ),
        )
        # Static parameters: op:planet sits at (400, 240); a single-axis move
        # must not compose a no-op Change for the untouched axis.
        state, commit = self.captured_move(operation="op:planet", x=410, y=240)
        commit.assert_called_once()
        self.assertEqual(
            commit.call_args.args[1].changes,
            (SetOperationParameterChange("op:planet", "cx", 410),),
        )
        before = self.state(48)
        revisions = self.revision_shape()
        state, commit = self.captured_move(operation="op:planet", x=410, y=240)
        commit.assert_not_called()
        self.assertEqual(state, before)
        self.assertEqual(self.revision_shape(), revisions)

    def test_move_keeps_policy_and_core_noop_guards(self) -> None:
        before = self.state(48)
        revisions = self.revision_shape()

        def deny(document: dict[str, Any], actor: str, transaction: Any) -> None:
            raise PolicyEnforcementError("policy fixture denies the move")

        # The deduplication must not bypass the Proposal Policy boundary.
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action("move", tick=48, operation="op:satellite", x=510, y=346, status=403)
        self.assertEqual(self.state(48), before)
        self.assertEqual(self.revision_shape(), revisions)
        # Nor the Core no-op validation for existing keyframes.
        self.action(
            "track-keyframe",
            tick=48,
            track="track:satellite-cx",
            value=400,
            status=400,
        )
        self.assertEqual(self.state(48), before)
        self.assertEqual(self.revision_shape(), revisions)
        # After both guards the same request still succeeds.
        self.action("move", tick=48, operation="op:satellite", x=510, y=346)
        self.assertEqual(len(self.revision_shape()), 2)

    # ------------------------------------------------------------------
    # T1: kept R1 behavior on the same fixtures
    # ------------------------------------------------------------------

    def test_four_channel_first_frame_commit_stays_atomic(self) -> None:
        document = load_document(SPEC_EXAMPLE)
        document["animation"]["content"] = []
        group_id = document["groups"][0]["id"]
        self.open_document(document)
        base_revision = self.studio.head
        expected_values = {
            "translate.x": 0.3,
            "translate.y": -0.1,
            "rotation_degrees": 10,
            "scale": 1.5,
        }
        parents = [base_revision]
        for index, (channel, value) in enumerate(expected_values.items()):
            with self.subTest(channel=channel):
                interpolation = "linear" if index % 2 == 0 else "ease-in-out"
                pending = self.action(
                    CREATE,
                    tick=17,
                    group_id=group_id,
                    property=channel,
                    value=value,
                    interpolation=interpolation,
                )
                preview = pending["preview"]
                with patch.object(
                    self.studio.store, "commit", wraps=self.studio.store.commit
                ) as commit:
                    accepted = self.action("accept-preview", tick=17, preview=preview["id"])
                    commit.assert_called_once()
                expected_base, transaction = commit.call_args.args
                self.assertEqual(expected_base, parents[-1])
                self.assertEqual(
                    transaction.changes,
                    (
                        CreateGroupTransformTrackChange(
                            preview["track"], group_id, channel, 24, interpolation
                        ),
                        AddKeyframeChange(preview["track"], preview["keyframe"], 0, value),
                    ),
                )
                self.assertEqual(
                    self.studio.store.revisions[accepted["revision"]].transaction_id,
                    transaction.transaction_id,
                )
                track = next(
                    track
                    for track in accepted["document"]["animation"]["content"]
                    if track["id"] == preview["track"]
                )
                self.assertEqual(
                    track["keyframes"],
                    [{"id": preview["keyframe"], "tick": 0, "value": value}],
                )
                self.assertEqual(
                    accepted["groupTrackTargets"][group_id][channel]["track"], preview["track"]
                )
                parents.append(accepted["revision"])
        self.assertEqual(len(self.revision_shape()), 5)
        for child, parent in zip(parents[1:], parents[:-1], strict=True):
            self.assertEqual(self.studio.store.revisions[child].parent_ids, (parent,))

    def test_anchored_accept_save_reopen_and_final_export_survive(self) -> None:
        document = load_document(DEMO)
        self.open_document(document)
        track = next(
            track
            for track in document["animation"]["content"]
            if track["target"]["property"] == "translate.y" and track["target"].get("group")
        )
        key = next(frame for frame in track["keyframes"] if frame["tick"] == 60)
        anchored = self.action(
            "preview-keyframe", tick=60, track=track["id"], value=key["value"] + 0.05
        )["preview"]
        from svm.proposals import ProposalAcceptor

        with patch.object(
            ProposalAcceptor,
            "accept_anchored",
            autospec=True,
            side_effect=ProposalAcceptor.accept_anchored,
        ) as accept_anchored:
            accepted = self.action("accept-preview", tick=60, preview=anchored["id"])
            accept_anchored.assert_called_once()
        self.assertEqual(accepted["motionValues"][track["id"]], key["value"] + 0.05)
        saved = json.loads(json.dumps(accepted["document"]))
        reopened = self.open_document(saved)
        self.assertEqual(reopened["document"], saved)
        reference = self.state(60)
        self.assertEqual(reference["revision"], reopened["revision"])
        self.assertEqual(reference["svg"], accepted["svg"])
        self.assertEqual(
            ElementTree.fromstring(reference["svg"]).get("data-svm-quality"), Quality.FINAL
        )


if __name__ == "__main__":
    unittest.main()
