"""Independent R8 HTTP acceptance for signed contract 9beef35, sections 1–6."""

from __future__ import annotations

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch
from xml.etree import ElementTree

import studio_group_keyframe_edit_r7_fixtures as r7
import studio_style_opacity_r8_fixtures as f
import test_studio_group_keyframes_r6 as r6
import test_studio_group_motion_r5 as r5

from svm import AddKeyframeChange, CreateStyleTrackChange, SetKeyframeValueChange
from svm.change_authority import resolve_transaction_intents
from svm.policies import PolicyEnforcementError
from svm.proposals import ProposalAcceptor

EDIT = "preview-edit-opacity"
ACCEPT = "accept-preview"
CLEAR = "clear-preview"
CREATE_FIELDS = {"operation": "create", "entity": f.FACE, "tick": 24}
ADD_FIELDS = {"operation": "add", "track": f.HALO_TRACK, "tick": 12, "value": 0.45}
EDIT_FIELDS = {
    "operation": "edit",
    "track": f.HALO_TRACK,
    "keyframe": "keyframe:halo-opacity-0024",
    "tick": 24,
    "value": 0.55,
}


def render_opacity(svg, entity):
    root = ElementTree.fromstring(svg)
    assert root.get("data-svm-quality") == "FINAL"
    group = next(node for node in root.iter() if node.get("data-svm-entity") == entity)
    return float(group.get("opacity", "1"))


class StudioOpacityR8Test(unittest.TestCase):
    def setUp(self):
        rig = r6.StudioGroupKeyframesR6Test()
        self.rig = rig
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        self.action = rig.action
        self.state = rig.state
        self.snapshot = rig.snapshot
        self.assert_unchanged = rig.assert_unchanged

    def preview(self, **fields):
        tick = fields.get("tick", 0)
        before = self.state(tick)
        result = self.action(EDIT, **fields)
        self.assertEqual({**result, "preview": before["preview"]}, before)
        candidate = result["preview"]
        self.assertEqual(candidate["kind"], "style-opacity")
        self.assertEqual(candidate["operation"], fields["operation"])
        self.assertIsInstance(candidate["id"], str)
        self.assertTrue(candidate["id"].startswith("preview:studio:"))
        return candidate

    def accept_one(self, preview, tick, expected_changes):
        parent = self.rig.studio.head
        revisions = dict(self.rig.studio.store.revisions)
        with patch.object(
            ProposalAcceptor, "accept", autospec=True, side_effect=ProposalAcceptor.accept
        ) as accept:
            accepted = self.action(ACCEPT, tick=tick, preview=preview["id"])
        accept.assert_called_once()
        transaction = accept.call_args.args[2].transaction
        self.assertEqual(transaction.changes, expected_changes)
        store = self.rig.studio.store
        child = accepted["revision"]
        self.assertNotEqual(child, parent)
        self.assertEqual({key: store.revisions[key] for key in revisions}, revisions)
        self.assertEqual(set(store.revisions), set(revisions) | {child})
        self.assertEqual(store.revisions[child].parent_ids, (parent,))
        self.assertIsNone(accepted["preview"])
        self.assertEqual(accepted["tick"], tick)
        return accepted

    def test_o1_atomic_creation_defaults_endpoints_and_easing(self):
        variants = ({}, {"value": 0}, {"value": 1, "interpolation": "ease-in-out"})
        for fields in variants:
            with self.subTest(fields=fields):
                document = f.demo_document()
                f.style_of(document, f.FACE)["opacity"] = 0.625
                self.action("open", document=document)
                before = self.snapshot(24)
                preview = self.preview(**CREATE_FIELDS, **fields)
                value = fields.get("value", 0.625)
                easing = fields.get("interpolation", "linear")
                self.assertEqual(
                    (preview["entity"], preview["keyframe_tick"], preview["value"]),
                    (f.FACE, 0, value),
                )
                self.assertEqual(preview["interpolation"], easing)
                self.assertEqual(self.rig.studio.store.revisions, before[2])
                accepted = self.accept_one(
                    preview,
                    48,
                    (
                        CreateStyleTrackChange(preview["track"], f.FACE, "opacity", 24, easing),
                        AddKeyframeChange(preview["track"], preview["keyframe"], 0, value),
                    ),
                )
                expected = deepcopy(document)
                expected["animation"]["content"].append(
                    {
                        "id": preview["track"],
                        "target": {"entity": f.FACE, "property": "opacity"},
                        "interpolation": easing,
                        "value_type": "number",
                        "keyframes": [{"id": preview["keyframe"], "tick": 0, "value": value}],
                    }
                )
                self.assertEqual(accepted["document"], expected)
                self.assertEqual(render_opacity(accepted["svg"], f.FACE), value)
                self.assertEqual(self.action("undo", tick=24)["svg"], before[0]["svg"])
                self.assertEqual(self.action("redo", tick=48), accepted)
                snapshot = self.snapshot(48)
                self.action(EDIT, status=400, **CREATE_FIELDS)
                self.assert_unchanged(snapshot)

    def test_o1_timebase_and_motion_version_are_resolved_by_existing_contract(self):
        for variant, timebase, version in (
            ("static", 24, "svm-motion@0.5"),
            ("empty timeline", 30, "svm-motion@0.5"),
            ("camera", 30, "svm-motion@0.6"),
        ):
            with self.subTest(variant=variant):
                document = f.demo_document()
                if variant == "static":
                    document["animation"] = {"content": [], "construction_scheduling_hints": []}
                else:
                    document["animation"] = {
                        "semantics_version": "svm-motion@0.4",
                        "timebase": {"ticks_per_second": timebase},
                        "content": [],
                        "construction_scheduling_hints": [],
                    }
                if variant == "camera":
                    document["animation"]["semantics_version"] = version
                    document["presentation"]["camera"] = {
                        "position": [0, 0],
                        "rotation_degrees": 0,
                        "scale": 1,
                    }
                self.action("open", document=document)
                preview = self.preview(operation="create", entity=f.FACE)
                result = self.action(ACCEPT, preview=preview["id"])
                animation = result["document"]["animation"]
                self.assertEqual(animation["semantics_version"], version)
                self.assertEqual(animation["timebase"], {"ticks_per_second": timebase})
                self.assertEqual(result["document"]["presentation"], document["presentation"])

    def test_o1_legacy_numeric_track_prevents_incompatible_semantics_upgrade(self):
        document = r5.load_document(f.ROOT / "examples/001-head-basic.svm.json")
        document["animation"] = {
            "semantics_version": "svm-motion@0.1",
            "construction_scheduling_hints": [],
            "timebase": {"ticks_per_second": 24},
            "content": [
                {
                    "id": "track:r8-legacy-tolerance",
                    "target": {"operation": "op:head_refine", "parameter": "tolerance"},
                    "value_type": "number",
                    "keyframes": [
                        {"id": "keyframe:r8-legacy-tolerance-0", "tick": 0, "value": 0.01}
                    ],
                }
            ],
        }
        self.action("open", document=document)
        before = self.snapshot(12)
        self.action(EDIT, status=400, operation="create", entity="entity:head", tick=12)
        self.assert_unchanged(before)

    def test_o2_same_sample_insertion_changes_eased_neighbors(self):
        self.action("open", document=f.demo_document())
        for tick, value in ((6, 0.378125), (12, 0.55), (18, 0.721875)):
            self.assertEqual(render_opacity(self.state(tick)["svg"], f.HALO), value)
        pending = self.preview(**{**ADD_FIELDS, "value": 0.55})
        self.action(ACCEPT, preview=pending["id"], tick=48)
        for tick, value in ((6, 0.425), (12, 0.55), (18, 0.675)):
            self.assertEqual(render_opacity(self.state(tick)["svg"], f.HALO), value)
        before = self.snapshot(12)
        self.action(
            EDIT,
            status=400,
            operation="edit",
            track=f.HALO_TRACK,
            keyframe=pending["keyframe"],
            tick=12,
            value=0.55,
        )
        self.assert_unchanged(before)

    def test_o2_locked_add_and_edit_write_only_the_intended_key(self):
        document = f.demo_document()
        self.action("open", document=document)
        for fields in (
            ADD_FIELDS,
            EDIT_FIELDS,
            {**EDIT_FIELDS, "keyframe": "keyframe:halo-opacity-0000", "tick": 0, "value": 1},
        ):
            operation = fields["operation"]
            with self.subTest(fields=fields):
                preview = self.preview(**fields)
                moved = self.state(48)["preview"]
                for key in (
                    "id",
                    "kind",
                    "operation",
                    "entity",
                    "track",
                    "keyframe",
                    "keyframe_tick",
                    "value",
                    "interpolation",
                ):
                    self.assertEqual(moved[key], preview[key])
                self.assertEqual(preview["keyframe_tick"], fields["tick"])
                self.assertEqual(preview["entity"], f.HALO)
                self.assertEqual(preview["track"], f.HALO_TRACK)
                self.assertEqual(preview["interpolation"], "ease-in-out")
                value = fields["value"]
                self.assertEqual(preview["value"], value)
                expected = deepcopy(document)
                keys = r6.track_by_id(expected, f.HALO_TRACK)["keyframes"]
                if operation == "add":
                    key = {"id": preview["keyframe"], "tick": fields["tick"], "value": value}
                    keys.insert(1, key)
                    change = AddKeyframeChange(f.HALO_TRACK, key["id"], key["tick"], value)
                else:
                    self.assertEqual(preview["keyframe"], fields["keyframe"])
                    f.key_at({"keyframes": keys}, fields["tick"])["value"] = value
                    change = SetKeyframeValueChange(f.HALO_TRACK, fields["keyframe"], value)
                result = self.accept_one(preview, 48, (change,))
                self.assertEqual(result["document"], expected)
                self.assertEqual(result["svg"], moved["svg"])
                self.assertEqual(render_opacity(self.state(fields["tick"])["svg"], f.HALO), value)
                document = result["document"]

    def test_o2_fixed_samples_between_keys_and_at_held_tail(self):
        for easing, samples in (
            ("linear", (0.125, 0.375, 0.625, 0.875, 1)),
            ("ease-in-out", (0.078125, 0.421875, 0.578125, 0.921875, 1)),
        ):
            with self.subTest(easing=easing):
                document = f.demo_document()
                track = r6.track_by_id(document, f.HALO_TRACK)
                track["interpolation"] = easing
                track["keyframes"] = track["keyframes"][:3]
                for key, value in zip(track["keyframes"], (0, 0.25, 1), strict=True):
                    key["value"] = value
                self.action("open", document=document)
                preview = self.preview(**{**EDIT_FIELDS, "value": 0.5})
                self.action(ACCEPT, tick=60, preview=preview["id"])
                for tick, value in zip((6, 18, 30, 42, 60), samples, strict=True):
                    state = self.state(tick)
                    self.assertEqual(state["motionValues"][f.HALO_TRACK], value)
                    self.assertEqual(render_opacity(state["svg"], f.HALO), value)
                tail = self.preview(
                    operation="edit",
                    track=f.HALO_TRACK,
                    tick=48,
                    keyframe="keyframe:halo-opacity-0048",
                    value=0,
                )
                self.action(ACCEPT, preview=tail["id"])
                self.assertEqual(render_opacity(self.state(1_000_000)["svg"], f.HALO), 0)

    def test_o2_identity_collisions_keep_existing_ids_and_choose_first_suffix(self):
        document = f.demo_document()
        self.action("open", document=document)
        initial = self.preview(**ADD_FIELDS)
        self.action(CLEAR, preview=initial["id"])
        track = r6.track_by_id(document, f.HALO_TRACK)
        track["keyframes"][0]["id"] = initial["keyframe"]
        track["keyframes"][1]["id"] = initial["keyframe"] + "-2"
        self.action("open", document=document)
        first = self.preview(**ADD_FIELDS)
        second = self.preview(**ADD_FIELDS)
        self.assertEqual(first["keyframe"], initial["keyframe"] + "-3")
        self.assertEqual(second["keyframe"], first["keyframe"])
        self.assertNotEqual(second["id"], first["id"])
        accepted = self.action(ACCEPT, preview=second["id"])
        keys = r6.track_by_id(accepted["document"], f.HALO_TRACK)["keyframes"]
        self.assertEqual([key for key in keys if key["tick"] != 12], track["keyframes"])

    def test_o3_validation_and_bad_confirm_preserve_pending(self):
        document = f.demo_document()
        self.action("open", document=document)
        pending = self.preview(**ADD_FIELDS)
        before = self.snapshot(12)
        bad = (
            {**ADD_FIELDS, "tick": 0},
            {**ADD_FIELDS, "tick": 24},
            {**ADD_FIELDS, "tick": 12.0},
            {**ADD_FIELDS, "tick": True},
            {**ADD_FIELDS, "tick": "12"},
            {**ADD_FIELDS, "track": "track:missing"},
            {**EDIT_FIELDS, "tick": 12},
            {**EDIT_FIELDS, "keyframe": "keyframe:missing"},
            {**EDIT_FIELDS, "value": 0.8},
            {**CREATE_FIELDS, "entity": f.HALO},
            {**CREATE_FIELDS, "entity": "entity:missing"},
            {**CREATE_FIELDS, "interpolation": "hold"},
            {**CREATE_FIELDS, "property": "fill"},
            {**CREATE_FIELDS, "timebase": 30},
            {**CREATE_FIELDS, "keyframe": "keyframe:client"},
            {**ADD_FIELDS, "operation": "fill"},
            {**ADD_FIELDS, "entity": f.HALO},
            *(
                {**ADD_FIELDS, "value": value}
                for value in (-0.1, 1.1, True, "1", None, float("inf"), float("nan"), 10**400)
            ),
        )
        fill_track = next(
            track["id"]
            for track in document["animation"]["content"]
            if track["target"].get("property") == "fill"
        )
        for fields in (*bad, {**ADD_FIELDS, "track": fill_track}):
            with self.subTest(fields=fields):
                self.action(EDIT, status=400, **fields)
                self.assert_unchanged(before)
        for action in (ACCEPT, CLEAR):
            for fields in (
                {},
                {"preview": None},
                {"preview": 3},
                {"preview": pending["id"], "value": 1},
            ):
                self.action(action, status=400, **fields)
                self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        document["presentation"]["styles"] = [
            style for style in document["presentation"]["styles"] if style["entity"] != f.FACE
        ]
        self.action("open", document=document)
        before = self.snapshot(24)
        self.action(EDIT, status=400, **CREATE_FIELDS)
        self.assert_unchanged(before)

    def test_o3_real_denies_use_separate_public_and_core_only_load_paths(self):
        base = f.demo_document()
        for denied_intent in ("add_keyframe", "create_style_track"):
            self.action("open", document=base)
            before = self.snapshot(0)
            response = self.action(
                "open", status=400, document=f.with_deny(base, denied_intent, "*")
            )
            self.assertIn("edit_permissions", response["error"])
            self.assert_unchanged(before)
        for action, subject, fields in (
            ("set_keyframe_value", f.HALO_TRACK, EDIT_FIELDS),
            ("add_keyframe", f.HALO_TRACK, ADD_FIELDS),
            ("add_keyframe", "*", CREATE_FIELDS),
        ):
            with self.subTest(action=action, subject=subject):
                denied = f.with_deny(base, action, subject)
                if action == "add_keyframe":
                    with patch("svm.studio._validate_schema"):
                        self.action("open", document=denied)
                else:
                    self.action("open", document=denied)
                before = self.snapshot(fields["tick"])
                error = self.action(EDIT, status=403, **fields)["error"]
                self.assertIn(f"from {action}", error)
                self.assert_unchanged(before)
                with patch("svm.proposals.enforce_transaction_policies"):
                    candidate = self.preview(**fields)
                before = self.snapshot(fields["tick"])
                error = self.action(ACCEPT, status=403, preview=candidate["id"])["error"]
                self.assertIn(f"from {action}", error)
                self.assert_unchanged(before)

    def test_o3_injected_create_intent_deny_leaves_no_partial_track(self):
        self.action("open", document=f.demo_document())

        def deny(_document, actor, transaction):
            self.assertEqual(actor, "editor:studio")
            create, add = resolve_transaction_intents(transaction)
            self.assertEqual(create, ("create_style_track", f.FACE, "opacity"))
            self.assertEqual(add[0], "add_keyframe")
            raise PolicyEnforcementError("injected R8 create-style intent denial")

        before = self.snapshot(24)
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action(EDIT, status=403, **CREATE_FIELDS)
        self.assert_unchanged(before)
        candidate = self.preview(**CREATE_FIELDS)
        before = self.snapshot(24)
        with patch("svm.proposals.enforce_transaction_policies", side_effect=deny):
            self.action(ACCEPT, status=403, preview=candidate["id"])
        self.assert_unchanged(before)
        self.action(ACCEPT, preview=candidate["id"])

    def test_o4_candidate_lifecycle_and_concurrent_confirmation(self):
        document = f.demo_document()
        opened = self.action("open", document=document)
        base = opened["revision"]
        first = self.preview(**ADD_FIELDS)
        current = self.preview(**EDIT_FIELDS)
        self.assertNotEqual(current["id"], first["id"])
        before = self.snapshot(24)
        for action in (ACCEPT, CLEAR):
            self.action(action, preview=first["id"], status=409)
            self.action(action, revision="revision:stale", preview=current["id"], status=409)
        self.assert_unchanged(before)
        self.action(CLEAR, preview=current["id"])
        self.action(ACCEPT, preview=current["id"], status=409)
        fresh = self.preview(**EDIT_FIELDS)
        self.assertNotEqual(fresh["id"], current["id"])
        request = dict(action=ACCEPT, revision=base, preview=fresh["id"], tick=48)
        barrier = threading.Barrier(2, timeout=10)

        def send():
            barrier.wait()
            return self.rig.request(request)

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(send) for _ in range(2)]
            statuses = sorted(call.result(timeout=45)[0] for call in calls)
        self.assertEqual(statuses, [200, 409])
        self.assertEqual(len(self.rig.studio.store.revisions), 2)
        self.action(ACCEPT, preview=fresh["id"], status=409)
        self.action("undo")
        self.assertEqual(self.rig.studio.head, base)
        after_undo = self.preview(**EDIT_FIELDS)
        self.assertNotEqual(after_undo["id"], fresh["id"])
        self.action("open", document=document)
        reopened = self.preview(**EDIT_FIELDS)
        self.assertNotEqual(reopened["id"], after_undo["id"])
        self.action(CLEAR, preview=after_undo["id"], status=409)
        self.assertEqual(self.state(24)["preview"]["id"], reopened["id"])

    def test_o4_faults_keep_project_and_pending_at_all_boundaries(self):
        self.action("open", document=f.demo_document())
        kept = self.preview(**CREATE_FIELDS)
        for action, fields in ((EDIT, ADD_FIELDS), (ACCEPT, {"preview": kept["id"], "tick": 25})):
            before = self.snapshot(24)
            for fault in r5.StudioGroupMotionR5Test.FAULTS.values():
                with fault():
                    self.action(action, status=400, **fields)
                self.assert_unchanged(before)
        child = self.action(ACCEPT, preview=kept["id"])
        for navigation in ("undo", "redo"):
            self.preview(**EDIT_FIELDS)
            before = self.snapshot(24)
            for fault in r5.StudioGroupMotionR5Test.FAULTS.values():
                with fault():
                    self.action(navigation, tick=24, status=400)
                self.assert_unchanged(before)
            result = self.action(navigation, tick=24)
            self.assertIsNone(result["preview"])
        self.assertEqual(result["revision"], child["revision"])

    def test_o6_segment_isolation_and_legacy_opacity_edit(self):
        document = f.demo_document()
        self.action("open", document=document)
        edit = {
            key: value for key, value in EDIT_FIELDS.items() if key in {"tick", "track", "value"}
        }
        direct = self.action("track-keyframe", **edit)
        self.assertEqual(render_opacity(direct["svg"], f.HALO), EDIT_FIELDS["value"])
        pending = self.preview(**ADD_FIELDS)
        segment = self.action("prepare-demo-segment", tick=24)["segment"]
        before = self.snapshot(24)
        self.action("accept-segment", preview=pending["id"], status=409)
        self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        accepted = self.action("accept-segment", preview=segment["id"])
        self.assertIsNone(accepted["preview"])
        self.assertEqual(self.state(segment["lastTick"])["svg"], segment["lastSvg"])

    def test_o6_phase1_rejects_all_opacity_operations_and_keeps_legacy_flow(self):
        with r7.phase1_reference() as bundle:
            self.rig.start_server(reference_bundle=bundle)
            recovery = self.action("recovery")
            document = recovery["document"]
            styled = document["presentation"]["styles"][0]["entity"]
            before = self.snapshot(12)
            for fields in ({**CREATE_FIELDS, "entity": styled}, ADD_FIELDS, EDIT_FIELDS):
                self.action(EDIT, status=400, **fields)
                self.assert_unchanged(before)
            track = next(
                track["id"]
                for track in document["animation"]["content"]
                if track["target"].get("property") == "translate.x"
            )
            anchored = self.action("preview-keyframe", track=track, tick=12, value=17)["preview"]
            accepted = self.action(ACCEPT, tick=12, preview=anchored["id"])
            self.assertIsNotNone(accepted["source"])


if __name__ == "__main__":
    unittest.main()
