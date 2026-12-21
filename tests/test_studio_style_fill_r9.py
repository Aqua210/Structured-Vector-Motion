"""Independent R9 HTTP acceptance for signed contract ce1961c, sections 1–7."""

from __future__ import annotations

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch

import studio_group_keyframe_edit_r7_fixtures as r7
import studio_style_fill_r9_fixtures as f
import studio_style_opacity_r8_fixtures as opacity
import test_studio_group_keyframes_r6 as r6
import test_studio_group_motion_r5 as r5

from svm import AddKeyframeChange, CreateStyleTrackChange, SetKeyframeValueChange
from svm.change_authority import resolve_transaction_intents
from svm.policies import PolicyEnforcementError
from svm.proposals import ProposalAcceptor
from svm.studio import Studio

EDIT = "preview-edit-fill"
ACCEPT = "accept-preview"
CLEAR = "clear-preview"
CREATE_FIELDS = {"operation": "create", "entity": f.FACE, "tick": 48}
ADD_FIELDS = {"operation": "add", "track": f.BODY_TRACK, "tick": 24, "value": "none"}
EDIT_FIELDS = {
    "operation": "edit",
    "track": f.BODY_TRACK,
    "keyframe": f.BODY_EDIT_KEY,
    "tick": 48,
    "value": "#ff6b8a80",
}


class StudioFillR9Test(unittest.TestCase):
    @staticmethod
    def faults():
        return (
            *r5.StudioGroupMotionR5Test.FAULTS.values(),
            lambda: patch.object(
                Studio, "_project", side_effect=ValueError("R9 injected projection failure")
            ),
        )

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
        self.assertEqual(candidate["kind"], "style-fill")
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

    def assert_sample(self, tick, entity, track, expected):
        state = self.state(tick)
        self.assertEqual(state["motionValues"][track], expected)
        self.assertEqual(f.entity_svg(state["svg"], entity).get("fill"), expected)
        return state

    def test_f1_create_defaults_explicit_colors_and_one_revision(self):
        for fields in (
            {},
            {"tick": 24},
            {"value": "none"},
            {"value": "#abcdef"},
            {"value": "#FEDcba80", "interpolation": "hold"},
        ):
            with self.subTest(fields=fields):
                document = f.demo_document()
                f.style_of(document, f.FACE)["fill"] = "#a1B2c380"
                self.action("open", document=document)
                preview_tick = fields.get("tick", CREATE_FIELDS["tick"])
                before = self.snapshot(preview_tick)
                pending = self.preview(**{**CREATE_FIELDS, **fields})
                value = fields.get("value", "#a1B2c380")
                self.assertEqual(pending["entity"], f.FACE)
                self.assertTrue(pending["track"].startswith("track:studio-fill-"))
                self.assertEqual(pending["keyframe_tick"], 0)
                self.assertEqual(pending["value"], value)
                self.assertEqual(pending["interpolation"], "hold")
                self.assertEqual(f.entity_svg(pending["svg"], f.FACE).get("fill"), value)
                self.assertEqual(self.rig.studio.store.revisions, before[2])
                accepted = self.accept_one(
                    pending,
                    72,
                    (
                        CreateStyleTrackChange(pending["track"], f.FACE, "fill", 24, "hold"),
                        AddKeyframeChange(pending["track"], pending["keyframe"], 0, value),
                    ),
                )
                expected = deepcopy(document)
                expected["animation"]["content"].append(
                    {
                        "id": pending["track"],
                        "target": {"entity": f.FACE, "property": "fill"},
                        "value_type": "color",
                        "interpolation": "hold",
                        "keyframes": [{"id": pending["keyframe"], "tick": 0, "value": value}],
                    }
                )
                self.assertEqual(accepted["document"], expected)
                self.assert_sample(0, f.FACE, pending["track"], value)
                self.assert_sample(1_000_000, f.FACE, pending["track"], value)
                self.assertEqual(self.action("undo", tick=preview_tick)["svg"], before[0]["svg"])
                self.assertEqual(self.action("redo", tick=72), accepted)

    def test_f2_locked_edit_operations_preserve_other_document_and_geometry(self):
        document = f.demo_document()
        self.action("open", document=document)
        for fields in (
            ADD_FIELDS,
            EDIT_FIELDS,
            {**EDIT_FIELDS, "value": "#FF6B8A80"},
            {**EDIT_FIELDS, "value": "#FF6B8AFF"},
            {**EDIT_FIELDS, "value": "#FF6B8A"},
            {**EDIT_FIELDS, "value": "#ff6b8a"},
            {**EDIT_FIELDS, "tick": 0, "keyframe": "keyframe:a-body-fill-0000", "value": "#123456"},
        ):
            with self.subTest(fields=fields):
                before = self.state(72)
                pending = self.preview(**fields)
                moved = self.state(72)["preview"]
                self.assertEqual(
                    {k: v for k, v in moved.items() if k != "svg"},
                    {k: v for k, v in pending.items() if k != "svg"},
                )
                self.assertEqual(pending["keyframe_tick"], fields["tick"])
                self.assertEqual(pending["entity"], f.BODY)
                self.assertEqual(pending["interpolation"], "hold")
                self.assertEqual(pending["value"], fields["value"])
                expected = deepcopy(document)
                keys = r6.track_by_id(expected, f.BODY_TRACK)["keyframes"]
                if fields["operation"] == "add":
                    key = {
                        "id": pending["keyframe"],
                        "tick": fields["tick"],
                        "value": fields["value"],
                    }
                    keys.append(key)
                    keys.sort(key=lambda row: row["tick"])
                    change = AddKeyframeChange(f.BODY_TRACK, key["id"], key["tick"], key["value"])
                else:
                    self.assertEqual(pending["keyframe"], fields["keyframe"])
                    next(key for key in keys if key["id"] == pending["keyframe"])["value"] = fields[
                        "value"
                    ]
                    change = SetKeyframeValueChange(
                        f.BODY_TRACK, fields["keyframe"], fields["value"]
                    )
                accepted = self.accept_one(pending, 72, (change,))
                self.assertEqual(accepted["document"], expected)
                self.assertEqual(accepted["svg"], moved["svg"])
                original = f.entity_svg(before["svg"], f.BODY)
                actual = f.entity_svg(accepted["svg"], f.BODY)
                self.assertEqual(
                    {k: v for k, v in actual.attrib.items() if k != "fill"},
                    {k: v for k, v in original.attrib.items() if k != "fill"},
                )
                self.assertEqual(
                    [node.attrib for node in actual.iter()][1:],
                    [node.attrib for node in original.iter()][1:],
                )
                self.assert_sample(fields["tick"], f.BODY, f.BODY_TRACK, fields["value"])
                if fields == ADD_FIELDS:
                    for tick, color in (
                        (23, "#7C5CFC"),
                        (24, "none"),
                        (47, "none"),
                        (48, "#FF6B8A"),
                    ):
                        self.assert_sample(tick, f.BODY, f.BODY_TRACK, color)
                if fields == EDIT_FIELDS:
                    for tick, color in (
                        (47, "none"),
                        (48, "#ff6b8a80"),
                        (95, "#ff6b8a80"),
                        (96, "#56C596"),
                        (168, "#7C5CFC"),
                        (192, "#7C5CFC"),
                    ):
                        self.assert_sample(tick, f.BODY, f.BODY_TRACK, color)
                if fields["tick"] == 0:
                    for tick, color in ((0, "#123456"), (23, "#123456"), (24, "none")):
                        self.assert_sample(tick, f.BODY, f.BODY_TRACK, color)
                document = accepted["document"]

    def test_f2_explicit_hex_insertion_preserves_both_boundary_intervals(self):
        document = f.demo_document()
        self.action("open", document=document)
        pending = self.preview(**{**ADD_FIELDS, "value": "#112233"})
        accepted = self.accept_one(
            pending, 72, (AddKeyframeChange(f.BODY_TRACK, pending["keyframe"], 24, "#112233"),)
        )
        expected = deepcopy(document)
        keys = r6.track_by_id(expected, f.BODY_TRACK)["keyframes"]
        keys.insert(1, {"id": pending["keyframe"], "tick": 24, "value": "#112233"})
        self.assertEqual(accepted["document"], expected)
        self.assert_sample(23, f.BODY, f.BODY_TRACK, "#7C5CFC")
        for tick in range(24, 48):
            self.assert_sample(tick, f.BODY, f.BODY_TRACK, "#112233")
        self.assert_sample(48, f.BODY, f.BODY_TRACK, "#FF6B8A")

    def test_f2_same_sample_and_tail_add_hold(self):
        self.action("open", document=f.demo_document())
        initial = self.state(24)
        candidate = self.preview(**{**ADD_FIELDS, "value": "#7C5CFC"})
        result = self.action(ACCEPT, preview=candidate["id"], tick=24)
        self.assertEqual(result["svg"], initial["svg"])
        self.assertNotEqual(result["revision"], initial["revision"])
        tail = self.preview(**{**ADD_FIELDS, "tick": 192, "value": "#00000000"})
        self.action(ACCEPT, preview=tail["id"])
        for tick, color in ((191, "#7C5CFC"), (192, "#00000000"), (1_000_000, "#00000000")):
            self.assert_sample(tick, f.BODY, f.BODY_TRACK, color)

    def test_f2_first_key_after_zero_clamps_before_and_after_edit(self):
        document = f.demo_document()
        track = r6.track_by_id(document, f.BODY_TRACK)
        track["keyframes"][0]["tick"] = 12
        self.action("open", document=document)
        self.assert_sample(0, f.BODY, f.BODY_TRACK, "#7C5CFC")
        key = track["keyframes"][0]
        candidate = self.preview(
            operation="edit", track=f.BODY_TRACK, tick=12, keyframe=key["id"], value="none"
        )
        self.action(ACCEPT, preview=candidate["id"], tick=72)
        for tick in (0, 11, 12, 47):
            self.assert_sample(tick, f.BODY, f.BODY_TRACK, "none")
        self.assert_sample(48, f.BODY, f.BODY_TRACK, "#FF6B8A")

    def test_f2_validation_and_bad_tokens_preserve_pending(self):
        document = f.demo_document()
        self.action("open", document=document)
        pending = self.preview(**ADD_FIELDS)
        before = self.snapshot(24)
        fields_to_reject = (
            *({**ADD_FIELDS, "tick": tick} for tick in (0, -1, 48, 24.0, True, "24", 1_000_001)),
            *(
                {**ADD_FIELDS, "value": value}
                for value in (
                    None,
                    False,
                    0,
                    "NONE",
                    "#abc",
                    "#12345G",
                    " #FF0000",
                    "#FFFFFF ",
                    "red",
                    "rgb(0,0,0)",
                )
            ),
            {**ADD_FIELDS, "track": opacity.HALO_TRACK},
            {**ADD_FIELDS, "track": "track:missing"},
            {**EDIT_FIELDS, "value": "#FF6B8A"},
            {**EDIT_FIELDS, "tick": 24},
            {**EDIT_FIELDS, "keyframe": "keyframe:missing"},
            {**CREATE_FIELDS, "entity": f.BODY},
            {**CREATE_FIELDS, "entity": "entity:missing"},
            {**CREATE_FIELDS, "interpolation": "linear"},
            {**CREATE_FIELDS, "interpolation": "ease-in-out"},
            {**CREATE_FIELDS, "property": "fill"},
            {**CREATE_FIELDS, "timebase": 30},
            {**CREATE_FIELDS, "track": "track:client"},
            {**ADD_FIELDS, "operation": "fill"},
            *({k: v for k, v in ADD_FIELDS.items() if k != missing} for missing in ADD_FIELDS),
        )
        for fields in fields_to_reject:
            with self.subTest(fields=fields):
                self.action(EDIT, status=400, **fields)
                self.assert_unchanged(before)
        for action in (ACCEPT, CLEAR):
            for fields in (
                {},
                {"preview": None},
                {"preview": ""},
                {"preview": 3},
                {"preview": pending["id"], "value": "none"},
            ):
                self.action(action, status=400, **fields)
                self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        document["presentation"]["styles"] = [
            style for style in document["presentation"]["styles"] if style["entity"] != f.FACE
        ]
        self.action("open", document=document)
        before = self.snapshot(48)
        self.action(EDIT, status=400, **CREATE_FIELDS)
        self.assert_unchanged(before)

    def test_f1_timebase_and_motion_version_are_resolved_by_existing_contract(self):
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

    def test_f1_legacy_numeric_track_prevents_incompatible_semantics_upgrade(self):
        document = r5.load_document(opacity.ROOT / "examples/001-head-basic.svm.json")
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

    def test_f2_identity_collisions_keep_existing_ids_and_choose_first_suffix(self):
        document = f.demo_document()
        self.action("open", document=document)
        initial = self.preview(**ADD_FIELDS)
        self.action(CLEAR, preview=initial["id"])
        track = r6.track_by_id(document, f.BODY_TRACK)
        track["keyframes"][0]["id"] = initial["keyframe"]
        track["keyframes"][1]["id"] = initial["keyframe"] + "-2"
        self.action("open", document=document)
        first = self.preview(**ADD_FIELDS)
        second = self.preview(**ADD_FIELDS)
        self.assertEqual(first["keyframe"], initial["keyframe"] + "-3")
        self.assertEqual(second["keyframe"], first["keyframe"])
        self.assertNotEqual(second["id"], first["id"])
        accepted = self.action(ACCEPT, preview=second["id"])
        keys = r6.track_by_id(accepted["document"], f.BODY_TRACK)["keyframes"]
        self.assertEqual([key for key in keys if key["tick"] != 24], track["keyframes"])

    def test_f3_real_denies_use_separate_public_and_core_only_load_paths(self):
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
            ("set_keyframe_value", f.BODY_TRACK, EDIT_FIELDS),
            ("add_keyframe", f.BODY_TRACK, ADD_FIELDS),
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

    def test_f3_injected_create_intent_deny_leaves_no_partial_track(self):
        self.action("open", document=f.demo_document())

        def deny(_document, actor, transaction):
            self.assertEqual(actor, "editor:studio")
            create, add = resolve_transaction_intents(transaction)
            self.assertEqual(create, ("create_style_track", f.FACE, "fill"))
            self.assertEqual(add[0], "add_keyframe")
            self.assertEqual(add[1], transaction.changes[0].track_id)
            self.assertEqual(add[2], transaction.changes[1].keyframe_id)
            raise PolicyEnforcementError("injected R9 create-style intent denial")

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

    def test_f4_candidate_lifecycle_and_concurrent_confirmation(self):
        document = f.demo_document()
        opened = self.action("open", document=document)
        base = opened["revision"]
        first = self.preview(**ADD_FIELDS)
        duplicate = self.preview(**ADD_FIELDS)
        self.assertNotEqual(first["id"], duplicate["id"])
        self.assertEqual(first["keyframe"], duplicate["keyframe"])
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

    def test_f4_faults_keep_project_and_pending_at_all_boundaries(self):
        self.action("open", document=f.demo_document())
        kept = self.preview(**CREATE_FIELDS)
        for action, fields in (
            (EDIT, ADD_FIELDS),
            (ACCEPT, {"preview": kept["id"], "tick": 25}),
            (CLEAR, {"preview": kept["id"], "tick": 25}),
        ):
            before = self.snapshot(24)
            for fault in self.faults():
                with fault():
                    self.action(action, status=400, **fields)
                self.assert_unchanged(before)
        cleared = self.action(CLEAR, preview=kept["id"], tick=24)
        self.assertIsNone(cleared["preview"])
        self.assertEqual(cleared["revision"], before[0]["revision"])
        child = self.action(ACCEPT, preview=self.preview(**CREATE_FIELDS)["id"])
        for navigation in ("undo", "redo"):
            self.preview(**EDIT_FIELDS)
            before = self.snapshot(24)
            for fault in self.faults():
                with fault():
                    self.action(navigation, tick=24, status=400)
                self.assert_unchanged(before)
            result = self.action(navigation, tick=24)
            self.assertIsNone(result["preview"])
        self.assertEqual(result["revision"], child["revision"])

    def test_f6_phase1_rejects_all_fill_operations_and_keeps_legacy_flow(self):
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
            self.action("track-keyframe", track=track, tick=12, value=17, status=400)
            self.assert_unchanged(before)
            anchored = self.action("preview-keyframe", track=track, tick=12, value=17)["preview"]
            accepted = self.action(ACCEPT, tick=12, preview=anchored["id"])
            self.assertIsNotNone(accepted["source"])

    def test_f1_track_identity_collision_and_stable_fresh_preview(self):
        document = f.demo_document()
        self.action("open", document=document)
        initial = self.preview(**CREATE_FIELDS)
        self.action(CLEAR, preview=initial["id"])
        tracks = document["animation"]["content"]
        tracks[0]["id"] = initial["track"]
        tracks[1]["id"] = initial["track"] + "-2"
        self.action("open", document=document)
        first = self.preview(**CREATE_FIELDS)
        second = self.preview(**CREATE_FIELDS)
        self.assertEqual(first["track"], initial["track"] + "-3")
        self.assertEqual(first["track"], second["track"])
        self.assertEqual(first["keyframe"], second["keyframe"])
        self.assertNotEqual(first["id"], second["id"])
        accepted = self.action(ACCEPT, preview=second["id"])
        self.assertEqual(accepted["document"]["animation"]["content"][:-1], tracks)

    def test_f6_legacy_numeric_and_opacity_routes_remain_independent(self):
        self.action("open", document=f.demo_document())
        pending = self.preview(**ADD_FIELDS)
        before = self.snapshot(24)
        self.action("track-keyframe", status=400, track=f.BODY_TRACK, tick=48, value="none")
        self.assert_unchanged(before)
        replacement = self.action(
            "preview-edit-opacity",
            operation="edit",
            track=opacity.HALO_TRACK,
            keyframe="keyframe:halo-opacity-0024",
            tick=24,
            value=0.5,
        )["preview"]
        self.assertEqual(replacement["kind"], "style-opacity")
        self.action(ACCEPT, preview=pending["id"], status=409)
        fill_again = self.preview(**ADD_FIELDS)
        before = self.snapshot(24)
        self.action(ACCEPT, preview=replacement["id"], status=409)
        self.action(CLEAR, preview=replacement["id"], status=409)
        self.assert_unchanged(before)
        self.action(CLEAR, preview=fill_again["id"])
        direct = self.action("track-keyframe", track=opacity.HALO_TRACK, tick=24, value=0.5)
        self.assertEqual(direct["motionValues"][opacity.HALO_TRACK], 0.5)
        pending = self.preview(**ADD_FIELDS)
        segment = self.action("prepare-demo-segment", tick=24)["segment"]
        before = self.snapshot(24)
        self.action("accept-segment", preview=pending["id"], status=409)
        self.assert_unchanged(before)
        self.action(CLEAR, preview=pending["id"])
        accepted = self.action("accept-segment", preview=segment["id"])
        self.assertIsNone(accepted["preview"])
        self.assertEqual(self.state(segment["lastTick"])["svg"], segment["lastSvg"])


if __name__ == "__main__":
    unittest.main()
