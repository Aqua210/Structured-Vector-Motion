"""Independent R10 HTTP acceptance for signed contract 385be05, sections 1–8."""

from __future__ import annotations

import math
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch

import studio_camera_motion_r10_fixtures as f
import studio_group_keyframe_edit_r7_fixtures as r7
import studio_style_opacity_r8_fixtures as opacity
import test_studio_group_keyframes_r6 as r6
import test_studio_group_motion_r5 as r5

from svm import (
    AddKeyframeChange,
    CreateCameraTransformTrackChange,
    MotionEvaluator,
    SetKeyframeValueChange,
)
from svm.change_authority import resolve_transaction_intents
from svm.policies import PolicyEnforcementError
from svm.proposals import ProposalAcceptor
from svm.studio import Studio

EDIT = "preview-edit-camera"
ACCEPT = "accept-preview"
CLEAR = "clear-preview"
KIND = "camera-motion"


class StudioCameraR10Test(unittest.TestCase):
    def setUp(self):
        self.rig = rig = r6.StudioGroupKeyframesR6Test()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        self.action, self.state = rig.action, rig.state
        self.snapshot, self.assert_unchanged = rig.snapshot, rig.assert_unchanged

    def preview(self, **fields):
        tick = fields.get("tick", 0)
        before = self.state(tick)
        result = self.action(EDIT, **fields)
        self.assertEqual({**result, "preview": before["preview"]}, before)
        pending = result["preview"]
        self.assertEqual(pending["kind"], KIND)
        self.assertEqual(pending["operation"], fields["operation"])
        self.assertTrue(pending["id"].startswith("preview:studio:"))
        self.assertEqual(pending["camera"], "presentation")
        return pending

    @staticmethod
    def create_fields(channel="position.x", **extra):
        return {"operation": "create", "property": channel, **extra}

    @staticmethod
    def fields(document, operation, channel, tick, value):
        track = f.camera_track(document, channel)
        fields = {"operation": operation, "track": track["id"], "tick": tick, "value": value}
        if operation == "edit":
            fields["keyframe"] = next(
                row["id"] for row in track["keyframes"] if row["tick"] == tick
            )
        return fields

    def accept_one(self, pending, tick, expected_changes):
        parent = self.rig.studio.head
        store = self.rig.studio.store
        revisions = dict(store.revisions)
        documents = {identity: store.get_document(identity) for identity in revisions}
        with patch.object(
            ProposalAcceptor, "accept", autospec=True, side_effect=ProposalAcceptor.accept
        ) as accept:
            accepted = self.action(ACCEPT, preview=pending["id"], tick=tick)
        accept.assert_called_once()
        self.assertEqual(accept.call_args.args[2].transaction.changes, expected_changes)
        child = accepted["revision"]
        self.assertEqual(set(store.revisions), set(revisions) | {child})
        self.assertEqual(store.revisions[child].parent_ids, (parent,))
        self.assertEqual({identity: store.revisions[identity] for identity in revisions}, revisions)
        self.assertEqual(
            {identity: store.get_document(identity) for identity in revisions}, documents
        )
        self.assertIsNone(accepted["preview"])
        return accepted

    def assert_camera_svg(self, state, document, tick):
        actual = f.svg_camera_matrix(state["svg"])
        expected = f.expected_matrix(document, tick)
        for actual_value, expected_value in zip(actual, expected, strict=True):
            self.assertTrue(
                math.isclose(actual_value, expected_value, rel_tol=1e-10, abs_tol=1e-10),
                (tick, actual, expected),
            )

    def test_cam1_create_four_channels_atomic_with_default_base_or_explicit_value(self):
        for index, channel in enumerate(f.CHANNELS):
            with self.subTest(channel=channel):
                document = f.without_camera_track(f.load(), channel)
                document["presentation"]["camera"] = {
                    "position": [3.5, -1.25],
                    "rotation_degrees": 13,
                    "scale": 1.25,
                }
                self.action("open", document=document)
                # Use a nonzero sampling tick; all new Tracks start at tick zero.
                fields = self.create_fields(channel, tick=36)
                if index % 2:
                    fields["value"] = 12 if channel != "scale" else 1.75
                    fields["interpolation"] = "ease-in-out"
                value = fields.get("value", f.camera_value(document, channel))
                interpolation = fields.get("interpolation", "linear")
                before = self.state(36)
                candidate = self.preview(**fields)
                self.assertEqual(candidate["keyframe_tick"], 0)
                self.assertEqual(candidate["value"], value)
                self.assertEqual(candidate["property"], channel)
                self.assertEqual(candidate["interpolation"], interpolation)
                moves = self.state(51)["preview"]
                self.assertEqual(
                    {key: val for key, val in moves.items() if key != "svg"},
                    {key: val for key, val in candidate.items() if key != "svg"},
                )
                accepted = self.accept_one(
                    candidate,
                    51,
                    (
                        CreateCameraTransformTrackChange(
                            candidate["track"], channel, 24, interpolation
                        ),
                        AddKeyframeChange(candidate["track"], candidate["keyframe"], 0, value),
                    ),
                )
                expected = deepcopy(document)
                expected["animation"]["content"].append(
                    {
                        "id": candidate["track"],
                        "target": {"camera": "presentation", "property": channel},
                        "interpolation": interpolation,
                        "value_type": "number",
                        "keyframes": [{"id": candidate["keyframe"], "tick": 0, "value": value}],
                    }
                )
                self.assertEqual(accepted["document"], expected)
                self.assertEqual(accepted["svg"], moves["svg"])
                self.assert_camera_svg(accepted, expected, 51)
                undone = self.action("undo", tick=36)
                self.assertEqual({**undone, "redo": before["redo"]}, before)
                self.assertEqual(self.action("redo", tick=51), accepted)

    def test_cam1_static_legacy_and_detected_document_timebase(self):
        for legacy, timebase in ((False, None), (True, 30)):
            document = f.load(f.SPEC_EXAMPLE)
            document["presentation"]["camera"] = {
                "position": [7, 8],
                "rotation_degrees": 0,
                "scale": 2,
            }
            document["animation"] = {"content": [], "construction_scheduling_hints": []}
            if legacy:
                document["animation"].update(
                    semantics_version="svm-motion@0.4", timebase={"ticks_per_second": timebase}
                )
            self.action("open", document=document)
            candidate = self.preview(**self.create_fields())
            actual_timebase = timebase or 24
            accepted = self.accept_one(
                candidate,
                12,
                (
                    CreateCameraTransformTrackChange(
                        candidate["track"], "position.x", actual_timebase
                    ),
                    AddKeyframeChange(candidate["track"], candidate["keyframe"], 0, 7),
                ),
            )
            self.assertEqual(
                accepted["document"]["animation"]["semantics_version"], "svm-motion@0.6"
            )
            self.assertEqual(
                accepted["document"]["animation"]["timebase"], {"ticks_per_second": actual_timebase}
            )
            self.assertEqual(accepted["document"]["presentation"], document["presentation"])

    def test_cam2_add_and_edit_all_channels_exact_changes_and_samples(self):
        for channel in f.CHANNELS:
            with self.subTest(channel=channel):
                base = f.load()
                self.action("open", document=base)
                for operation, tick, value in (
                    ("add", 36, 1.125 if channel == "scale" else -0.375),
                    ("edit", 42, 1.75 if channel == "scale" else 0.75),
                    ("edit", 0, 1.125 if channel == "scale" else -0.5),
                    ("add", 216, 1.5 if channel == "scale" else 2),
                ):
                    fields = self.fields(base, operation, channel, tick, value)
                    candidate = self.preview(**fields)
                    self.assertEqual(candidate["track"], fields["track"])
                    self.assertEqual(candidate["keyframe_tick"], tick)
                    self.assertEqual(candidate["interpolation"], "ease-in-out")
                    self.assertEqual(candidate["value"], value)
                    expected = deepcopy(base)
                    keys = f.camera_track(expected, channel)["keyframes"]
                    if operation == "add":
                        keys.append({"id": candidate["keyframe"], "tick": tick, "value": value})
                        keys.sort(key=lambda key: key["tick"])
                        change = AddKeyframeChange(
                            fields["track"], candidate["keyframe"], tick, value
                        )
                    else:
                        self.assertEqual(candidate["keyframe"], fields["keyframe"])
                        next(key for key in keys if key["id"] == fields["keyframe"])["value"] = (
                            value
                        )
                        change = SetKeyframeValueChange(fields["track"], fields["keyframe"], value)
                    moved = self.state(50)["preview"]
                    self.assertEqual(moved["id"], candidate["id"])
                    accepted = self.accept_one(candidate, 50, (change,))
                    self.assertEqual(accepted["document"], expected)
                    self.assertEqual(accepted["svg"], moved["svg"])
                    for sample_tick in (0, 9, 32, 36, 39, 42, 50, 204, 216, 1_000_000):
                        state = self.state(sample_tick)
                        sampled = MotionEvaluator(expected).sample_document(sample_tick)
                        expected_value = f.camera_value(sampled, channel)
                        self.assertEqual(state["motionValues"][fields["track"]], expected_value)
                        self.assert_camera_svg(state, expected, sample_tick)
                    base = expected

    def test_cam2_interpolation_values_first_key_clamp_and_explicit_same_sample(self):
        for interpolation, expected_values in (
            ("linear", (2.0, 4.0, 6.0)),
            ("ease-in-out", (1.25, 4.0, 6.75)),
        ):
            document = f.without_camera_track(f.load(), "position.x")
            track = f.add_camera_track(document, "position.x", ((12, 0), (36, 8)), interpolation)
            self.action("open", document=document)
            self.assertEqual(self.state(0)["motionValues"][track], 0)
            for tick, value in zip((18, 24, 30), expected_values, strict=True):
                self.assertAlmostEqual(self.state(tick)["motionValues"][track], value)
            before = self.state(24)
            pending = self.preview(operation="add", track=track, tick=24, value=4)
            after = self.action(ACCEPT, preview=pending["id"], tick=24)
            self.assertEqual(after["svg"], before["svg"])
            self.assertNotEqual(after["revision"], before["revision"])
            # The first existing key can be edited, including when it starts after zero.
            key = f.camera_track(after["document"], "position.x")["keyframes"][0]
            pending = self.preview(
                operation="edit", track=track, keyframe=key["id"], tick=12, value=1
            )
            self.action(ACCEPT, preview=pending["id"], tick=12)
            self.assertEqual(self.state(0)["motionValues"][track], 1)

    def test_cam3_bad_finite_values_reject_in_preview_and_accept(self):
        for make in (
            f.scale_offset_overflow,
            f.position_offset_overflow,
            lambda: f.position_offset_overflow("position.y"),
            f.rotation_offset_overflow,
            f.group_combination_overflow,
            f.group_offset_rotation_overflow,
            f.empty_scene_interior_overflow,
        ):
            case = make()
            self.action("open", document=case.document)
            fields = self.fields(case.document, "edit", case.channel, case.tick, case.value)
            before = self.snapshot(case.tick)
            scene = MotionEvaluator(case.replacement()).evaluate(case.tick).scene
            self.assertTrue(all(math.isfinite(value) for value in scene.camera_transform))
            broken = MotionEvaluator(case.replacement()).evaluate(25).scene
            if make in (f.group_combination_overflow, f.group_offset_rotation_overflow):
                self.assertTrue(all(math.isfinite(value) for value in broken.camera_transform))
                transform = next(
                    entity.geometry["matrix"]
                    for entity in broken.entities
                    if entity.geometry.get("kind") == "transform"
                )
                if make is f.group_combination_overflow:
                    self.assertFalse(math.isfinite(transform[0] * broken.camera_transform[0]))
                else:
                    self.assertFalse(
                        math.isfinite(
                            transform[4] * broken.camera_transform[0]
                            + transform[5] * broken.camera_transform[2]
                        )
                    )
            else:
                self.assertFalse(all(math.isfinite(value) for value in broken.camera_transform))
            self.action(EDIT, status=400, **fields)
            self.assert_unchanged(before)
            # Stage isolate from only the safety gate; recheck it at real acceptance.
            with patch.object(Studio, "_check_preview_safety"):
                staged = self.preview(**fields)
            before = self.snapshot(case.tick)
            self.action(ACCEPT, status=400, preview=staged["id"], tick=case.tick)
            self.assert_unchanged(before)

    def test_cam3_unrelated_geometry_does_not_block_non_scale_camera_authoring(self):
        document = f.load()
        path_example = f.load(f.ROOT / "examples/008-golden-d.svm.json")
        op = next(row for row in document["construction"]["operations"] if row["id"] == "op:a-face")
        path = next(
            row for row in path_example["construction"]["operations"] if row["type"] == "CreatePath"
        )
        op.update(type="CreatePath", parameters=path["parameters"])
        self.action("open", document=document)
        for channel in ("position.x", "position.y", "rotation_degrees"):
            pending = self.preview(**self.fields(document, "edit", channel, 42, 5))
            accepted = self.action(ACCEPT, preview=pending["id"], tick=42)
            document = accepted["document"]
            self.assert_camera_svg(accepted, document, 42)
        reopened = self.action("open", document=document)
        self.assertEqual(reopened["document"], document)

    def test_cam1_demo004_default_position_and_stable_collision_identity(self):
        for channel in ("position.x", "position.y"):
            document = f.load(f.POP_DEMO)
            self.action("open", document=document)
            fields = self.create_fields(channel, tick=48)
            old = self.preview(**fields)
            self.assertTrue(old["track"].startswith("track:studio-camera-"))
            self.assertEqual(old["value"], 128)
            self.action(CLEAR, preview=old["id"])
            tracks = document["animation"]["content"]
            tracks[0]["id"], tracks[1]["id"] = old["track"], old["track"] + "-2"
            self.action("open", document=document)
            first = self.preview(**fields)
            second = self.preview(**{**fields, "tick": 72})
            self.assertEqual(first["track"], old["track"] + "-3")
            self.assertEqual(second["track"], first["track"])
            self.assertEqual(second["keyframe"], first["keyframe"])
            self.assertNotEqual(second["id"], first["id"])
            accepted = self.action(ACCEPT, preview=second["id"], tick=48)
            self.assertEqual(accepted["document"]["animation"]["content"][:-1], tracks)
            self.assert_camera_svg(accepted, accepted["document"], 48)

    def test_cam1_and_cam2_malformed_inputs_are_atomic(self):
        document = f.load()
        self.action("open", document=document)
        track = f.DEMO_TRACKS["position.x"]
        pending = self.preview(operation="add", track=track, tick=36, value=0.4)
        before = self.snapshot(36)
        cases = [
            self.create_fields("scale"),
            self.create_fields("origin.x"),
            self.create_fields(None),
            {"operation": "create"},
            {"operation": "unknown"},
            {"operation": "add", "track": track, "tick": 0, "value": 2},
            {"operation": "add", "track": track, "tick": 30, "value": 2},
            {"operation": "edit", "track": track, "tick": 42, "keyframe": "wrong", "value": 2},
            {
                "operation": "edit",
                "track": track,
                "tick": 43,
                "keyframe": "keyframe:camera-position-x-0042",
                "value": 2,
            },
            self.fields(document, "edit", "position.x", 42, 0.08),
            {"operation": "add", "track": "track:a-body-fill", "tick": 36, "value": 2},
            {"operation": "add", "track": 42, "tick": 36, "value": 2},
            {"operation": "add", "track": track, "tick": 36},
            {
                "operation": "add",
                "track": track,
                "tick": 36,
                "value": 2,
                "keyframe": "keyframe:client",
            },
        ]
        for value in (False, True, None, "1", 10**400):
            cases.append(self.fields(document, "add", "position.x", 36, value))
        for tick in (False, True, None, -1, 0, 36.0, "36", 1_000_001):
            cases.append({"operation": "add", "track": track, "tick": tick, "value": 2})
        for value in (0, -1):
            cases.append(self.fields(document, "add", "scale", 36, value))
        for fields in cases:
            with self.subTest(fields=fields):
                self.action(EDIT, status=400, **fields)
                self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        document = f.without_camera_track(document, "position.x")
        self.action("open", document=document)
        before = self.snapshot(36)
        for invalid in (
            {"interpolation": "hold"},
            {"interpolation": 4},
            {"camera": "presentation"},
            {"track": "track:client"},
            {"timebase": 24},
            {"provenance": {}},
            {"value": None},
        ):
            self.action(EDIT, status=400, **self.create_fields(tick=36, **invalid))
            self.assert_unchanged(before)
        document = f.load(f.ROOT / "demo/002-style-rhythm/scene.svm.json")
        self.action("open", document=document)
        before = self.snapshot(36)
        self.action(EDIT, status=400, **self.create_fields(tick=36))
        self.assert_unchanged(before)

    def test_cam3_scale_positive_subnormal_and_normal_large_values(self):
        document = f.without_camera_track(f.load(), "scale")
        self.action("open", document=document)
        pending = self.preview(**self.create_fields("scale", tick=36, value=5e-324))
        result = self.action(ACCEPT, preview=pending["id"], tick=36)
        self.assertEqual(result["motionValues"][pending["track"]], 5e-324)
        document = result["document"]
        pending = self.preview(**self.fields(document, "edit", "scale", 0, 1e6))
        result = self.action(ACCEPT, preview=pending["id"], tick=36)
        self.assertEqual(result["motionValues"][pending["track"]], 1e6)
        self.action("open", document=result["document"])
        self.assertEqual(self.state(36)["motionValues"][pending["track"]], 1e6)

    def test_cam4_permissions_and_core_definition_boundaries(self):
        document = f.without_camera_track(f.load(), "position.y")
        self.action("open", document=document)
        before = self.snapshot(36)
        for name in ("create_camera_transform_track", "add_keyframe"):
            error = self.action("open", status=400, document=f.with_deny(document, name, "*"))[
                "error"
            ]
            self.assertIn(
                "unsupported actions" if name.startswith("create") else "edit_permissions", error
            )
            self.assert_unchanged(before)
        for name, subject, fields in (
            (
                "set_keyframe_value",
                f.DEMO_TRACKS["position.x"],
                self.fields(document, "edit", "position.x", 42, 0.1),
            ),
            (
                "add_keyframe",
                f.DEMO_TRACKS["position.x"],
                self.fields(document, "add", "position.x", 36, 0.1),
            ),
            ("add_keyframe", "*", self.create_fields("position.y", tick=36)),
        ):
            denied = f.with_deny(document, name, subject)
            if name == "add_keyframe":
                with patch("svm.studio._validate_schema"):
                    self.action("open", document=denied)
            else:
                self.action("open", document=denied)
            before = self.snapshot(fields["tick"])
            self.assertIn(name, self.action(EDIT, status=403, **fields)["error"])
            self.assert_unchanged(before)
            with patch("svm.proposals.enforce_transaction_policies"):
                staged = self.preview(**fields)
            before = self.snapshot(fields["tick"])
            self.assertIn(
                name,
                self.action(ACCEPT, status=403, preview=staged["id"], tick=fields["tick"])["error"],
            )
            self.assert_unchanged(before)
        self.action("open", document=document)
        fields = self.create_fields("position.y", tick=36)

        def deny(_document, actor, transaction):
            self.assertEqual(actor, "editor:studio")
            create, first = resolve_transaction_intents(transaction)
            self.assertEqual(
                create, ("create_camera_transform_track", "presentation", "position.y")
            )
            self.assertEqual(first[0], "add_keyframe")
            raise PolicyEnforcementError("injected R10 camera creation intent denial")

        before = self.snapshot(36)
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action(EDIT, status=403, **fields)
        self.assert_unchanged(before)
        staged = self.preview(**fields)
        before = self.snapshot(36)
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action(ACCEPT, status=403, preview=staged["id"], tick=36)
        self.assert_unchanged(before)
        self.action(ACCEPT, preview=staged["id"], tick=36)

    def test_cam4_real_observed_tracks_are_protected_by_new_and_legacy_routes(self):
        document = f.observed_camera_document()
        self.assertEqual(
            len(
                [
                    row
                    for row in document["animation"]["content"]
                    if row.get("provenance", {}).get("type") == "ObservedCameraTrack"
                ]
            ),
            4,
        )
        before = self.snapshot(0)
        self.assertIn("provenance", self.action("open", status=400, document=document)["error"])
        self.assert_unchanged(before)
        with patch("svm.studio._validate_schema"):
            self.action("open", document=document)
        for channel in f.CHANNELS:
            track = f.camera_track(document, channel)
            first = track["keyframes"][0]
            free = max(k["tick"] for k in track["keyframes"]) + 1
            proposed = 2.25 if channel == "scale" else 15.25
            before = self.snapshot(first["tick"])
            self.action(EDIT, status=400, **self.create_fields(channel))
            self.action(EDIT, status=400, **self.fields(document, "add", channel, free, proposed))
            self.action(
                EDIT, status=400, **self.fields(document, "edit", channel, first["tick"], proposed)
            )
            self.action(
                "track-keyframe", status=400, track=track["id"], tick=first["tick"], value=proposed
            )
            self.assert_unchanged(before)
        self.assertEqual(self.state(0)["document"], document)

    def test_cam5_concurrency_stale_token_and_cross_style_replacement(self):
        document = f.load()
        opened = self.action("open", document=document)
        fields = self.fields(document, "add", "position.x", 36, 0.1)
        first = self.preview(**fields)
        fill = self.action(
            "preview-edit-fill", operation="add", track="track:a-body-fill", tick=24, value="none"
        )["preview"]
        current = self.preview(**fields)
        opacity_preview = self.action(
            "preview-edit-opacity",
            operation="edit",
            track=opacity.HALO_TRACK,
            keyframe="keyframe:halo-opacity-0024",
            tick=24,
            value=0.5,
        )["preview"]
        fresh = self.preview(**fields)
        tokens = [row["id"] for row in (first, fill, current, opacity_preview, fresh)]
        self.assertEqual(len(set(tokens)), 5)
        self.assertEqual(first["keyframe"], current["keyframe"])
        self.assertEqual(first["keyframe"], fresh["keyframe"])
        before = self.snapshot(36)
        for old in tokens[:-1]:
            self.action(ACCEPT, status=409, preview=old, tick=36)
            self.action(CLEAR, status=409, preview=old, tick=36)
        for action in (ACCEPT, CLEAR):
            self.action(action, status=400, tick=36)
            self.action(action, status=409, revision="revision:stale", preview=fresh["id"], tick=36)
        self.assert_unchanged(before)
        self.action(CLEAR, preview=fresh["id"], tick=36)
        self.action(ACCEPT, status=409, preview=fresh["id"], tick=36)
        staged = self.preview(**fields)
        request = {
            "action": ACCEPT,
            "revision": opened["revision"],
            "preview": staged["id"],
            "tick": 50,
        }
        barrier = threading.Barrier(2, timeout=10)

        def send():
            barrier.wait()
            return self.rig.request(request)

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(send) for _ in range(2)]
            self.assertEqual(sorted(call.result(timeout=45)[0] for call in calls), [200, 409])
        self.assertEqual(len(self.rig.studio.store.revisions), 2)
        self.action("undo")
        staged = self.preview(**fields)
        self.action("open", document=document)
        rebuilt = self.preview(**fields)
        self.assertNotEqual(staged["id"], rebuilt["id"])
        self.action(CLEAR, preview=staged["id"], status=409)

    def test_cam5_prepare_and_history_failures_preserve_session_and_retry(self):
        document = f.load()
        self.action("open", document=document)
        first = self.fields(document, "add", "position.x", 36, 0.1)
        second = self.fields(document, "edit", "position.y", 42, 0.1)
        pending = self.preview(**first)
        faults = (
            *r5.StudioGroupMotionR5Test.FAULTS.values(),
            lambda: patch.object(
                Studio, "_project", side_effect=ValueError("CAM projection fixture")
            ),
        )
        for action, fields in ((EDIT, second), (ACCEPT, {"preview": pending["id"], "tick": 50})):
            before = self.snapshot(36)
            for fault in faults:
                with fault():
                    self.action(action, status=400, **fields)
                self.assert_unchanged(before)
        child = self.action(ACCEPT, preview=pending["id"], tick=50)
        for action in ("undo", "redo"):
            self.preview(**second)
            before = self.snapshot(36)
            for fault in faults:
                with fault():
                    self.action(action, status=400, tick=36)
                self.assert_unchanged(before)
            accepted = self.action(action, tick=36)
            self.assertIsNone(accepted["preview"])
        self.assertEqual(accepted["revision"], child["revision"])

    def test_cam7_normal_camera_legacy_rejected_and_phase1_protection(self):
        document = f.load()
        self.action("open", document=document)
        pending = self.preview(**self.fields(document, "add", "position.x", 36, 0.1))
        before = self.snapshot(36)
        self.action(
            "track-keyframe", status=400, track=f.DEMO_TRACKS["position.x"], tick=42, value=0.1
        )
        self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        self.action("track-keyframe", track=opacity.HALO_TRACK, tick=24, value=0.5)
        with r7.phase1_reference() as bundle:
            self.rig.start_server(reference_bundle=bundle)
            recovery = self.action("recovery")
            document = recovery["document"]
            before = self.snapshot(12)
            for channel in f.CHANNELS:
                track = f.camera_track(document, channel)
                key = track["keyframes"][0]
                self.assertEqual(track["provenance"]["type"], "ObservedCameraTrack")
                self.action(EDIT, status=400, **self.create_fields(channel))
                self.action(EDIT, status=400, operation="add", track=track["id"], tick=1, value=2)
                self.action(
                    EDIT,
                    status=400,
                    operation="edit",
                    track=track["id"],
                    keyframe=key["id"],
                    tick=key["tick"],
                    value=2,
                )
                self.action(
                    "track-keyframe", status=400, track=track["id"], tick=key["tick"], value=2
                )
                self.assert_unchanged(before)
            track = next(
                row
                for row in document["animation"]["content"]
                if row["target"].get("property") == "translate.x"
            )
            self.action("track-keyframe", status=400, track=track["id"], tick=12, value=17)
            staged = self.action("preview-keyframe", track=track["id"], tick=12, value=17)[
                "preview"
            ]
            accepted = self.action(ACCEPT, preview=staged["id"], tick=12)
            self.assertIsNotNone(accepted["source"])
            for channel in f.CHANNELS:
                self.assertEqual(
                    f.camera_track(accepted["document"], channel), f.camera_track(document, channel)
                )

    def test_cam2_key_collisions_and_numeric_same_value_normalization(self):
        document = f.load()
        self.action("open", document=document)
        fields = self.fields(document, "add", "position.x", 36, 0.1)
        initial = self.preview(**fields)
        self.action(CLEAR, preview=initial["id"])
        keys = f.camera_track(document, "position.x")["keyframes"]
        keys[0]["id"] = initial["keyframe"]
        keys[1]["id"] = initial["keyframe"] + "-2"
        self.action("open", document=document)
        candidate = self.preview(**fields)
        self.assertEqual(candidate["keyframe"], initial["keyframe"] + "-3")
        accepted = self.action(ACCEPT, preview=candidate["id"], tick=36)
        self.assertEqual(
            [
                key
                for key in f.camera_track(accepted["document"], "position.x")["keyframes"]
                if key["tick"] != 36
            ],
            keys,
        )
        before = self.snapshot(36)
        self.action(
            EDIT,
            status=400,
            operation="edit",
            track=fields["track"],
            keyframe=candidate["keyframe"],
            tick=36,
            value=0.10000000000000001,
        )
        self.assert_unchanged(before)

    def test_cam3_opposite_extreme_position_endpoints_keep_finite_interpolation(self):
        document = f.without_camera_track(f.load(), "position.x")
        # Large enough to catch naive float-subtraction or arbitrary authoring caps,
        # but the unit-camera affine bound and ordinary opening view remain finite.
        track = f.add_camera_track(document, "position.x", ((0, -1e100), (100, 0)))
        self.action("open", document=document)
        candidate = self.preview(**self.fields(document, "edit", "position.x", 100, 1e100))
        accepted = self.action(ACCEPT, preview=candidate["id"], tick=100)
        for tick, expected in ((0, -1e100), (25, -5e99), (50, 0), (75, 5e99), (100, 1e100)):
            state = self.state(tick)
            self.assertAlmostEqual(state["motionValues"][track] / 1e100, expected / 1e100)
            self.assert_camera_svg(state, accepted["document"], tick)
        self.action("open", document=accepted["document"])


if __name__ == "__main__":
    unittest.main()
