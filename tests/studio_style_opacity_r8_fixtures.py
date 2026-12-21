"""Reusable R8 opacity Documents and baseline observations with existing APIs."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import test_studio_group_keyframes_r6 as r6

from svm import AddKeyframeChange, CreateStyleTrackChange, MotionEvaluator, RevisionStore
from svm.change_authority import resolve_transaction_intents
from svm.proposals import Proposal, ProposalAcceptor, ProposalPolicyError
from svm.revisions import Transaction
from svm.studio import ACTOR

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo/002-style-rhythm/scene.svm.json"
HALO = "entity:halo"
FACE = "entity:a-face"
HALO_TRACK = "track:halo-opacity"
FACE_TRACK = "track:r8-fixture-face-opacity"
FACE_KEY = "keyframe:r8-fixture-face-opacity-0"
HALO_ADDED_KEY = "keyframe:r8-fixture-halo-opacity-12"


def demo_document() -> dict[str, Any]:
    return json.loads(DEMO.read_text(encoding="utf-8"))


def style_of(document: dict[str, Any], entity: str) -> dict[str, Any]:
    return next(style for style in document["presentation"]["styles"] if style["entity"] == entity)


def key_at(track: dict[str, Any], tick: int) -> dict[str, Any]:
    return next(key for key in track["keyframes"] if key["tick"] == tick)


def with_deny(document: dict[str, Any], action: str, target: str) -> dict[str, Any]:
    denied = deepcopy(document)
    denied["edit_permissions"].append(
        {
            "id": "permission:r8-fixture-deny",
            "actor": "editor:studio",
            "effect": "deny",
            "actions": [action],
            "targets": [target],
        }
    )
    return denied


def create_face_transaction(document: dict[str, Any], interpolation: str = "linear") -> Transaction:
    timebase = document["animation"]["timebase"]["ticks_per_second"]
    first_value = style_of(document, FACE)["opacity"]
    return Transaction(
        "transaction:r8-fixture-create-face-opacity",
        (
            CreateStyleTrackChange(FACE_TRACK, FACE, "opacity", timebase, interpolation),
            AddKeyframeChange(FACE_TRACK, FACE_KEY, 0, first_value),
        ),
    )


def add_halo_transaction() -> Transaction:
    return Transaction(
        "transaction:r8-fixture-add-halo-opacity",
        (AddKeyframeChange(HALO_TRACK, HALO_ADDED_KEY, 12, 0.5),),
    )


def probe_baseline() -> None:
    """Observe the released Studio and Core without assuming an R8 request shape."""
    rig = r6.StudioGroupKeyframesR6Test()
    rig.setUp()

    def log(case: str, **facts: Any) -> None:
        print(json.dumps({"case": case, **facts}, ensure_ascii=False))

    def record(case: str, action: str, tick: int = 0, **fields: Any) -> dict[str, Any]:
        before = rig.snapshot(tick)
        status, response = rig.request(
            {"action": action, "revision": before[0]["revision"], "tick": tick, **fields}
        )
        after = rig.snapshot(tick)
        log(
            case,
            action=action,
            status=status,
            same_revision=before[0]["revision"] == after[0]["revision"],
            same_document=before[0]["document"] == after[0]["document"],
            same_dag=before[2] == after[2],
            same_history=before[6] == after[6],
            same_candidate=before[7] is after[7],
            error=response.get("error"),
        )
        return response

    def inspect_value(transaction: Transaction, document: dict[str, Any]) -> dict[str, Any]:
        store = RevisionStore.create(document)
        assert store.head is not None
        head = store.head
        proposal = Proposal("proposal:r8-fixture", head, ACTOR, transaction)
        candidate = ProposalAcceptor().validate(store, proposal)
        assert store.head == head and len(store.revisions) == 1
        assert store.get_document(head) == document
        return candidate

    def observe_deny(case: str, document: dict[str, Any], transaction: Transaction) -> None:
        store = RevisionStore.create(document)
        assert store.head is not None
        head = store.head
        proposal = Proposal("proposal:r8-fixture-deny", head, ACTOR, transaction)
        try:
            ProposalAcceptor().accept(store, proposal)
        except ProposalPolicyError as exc:
            log(
                case,
                intents=resolve_transaction_intents(transaction),
                error=str(exc),
                same_head=store.head == head,
                same_document=store.get_document(head) == document,
                revision_count=len(store.revisions),
            )
        else:
            raise AssertionError(f"{case} unexpectedly accepted")

    try:
        document = demo_document()
        opened = rig.action("open", document=document)
        halo = r6.track_by_id(document, HALO_TRACK)
        face_tracks = [
            track
            for track in document["animation"]["content"]
            if track["target"] == {"entity": FACE, "property": "opacity"}
        ]
        log(
            "Demo 002 fixtures",
            halo_base_opacity=style_of(document, HALO)["opacity"],
            halo_track=HALO_TRACK,
            halo_added_tick=12,
            halo_edit_tick=24,
            halo_edit_key=key_at(halo, 24)["id"],
            halo_first_opacity=opened["motionValues"][HALO_TRACK],
            face_base_opacity=style_of(document, FACE)["opacity"],
            face_opacity_track_count=len(face_tracks),
            timebase=document["animation"]["timebase"],
        )
        assert not face_tracks and not any(key["tick"] == 12 for key in halo["keyframes"])
        record(
            "legacy Group preview on opacity Track",
            "preview-keyframe",
            tick=24,
            track=HALO_TRACK,
            value=0.5,
        )
        record(
            "legacy direct opacity edit at occupied tick",
            "track-keyframe",
            tick=24,
            track=HALO_TRACK,
            value=0.5,
        )
        record(
            "legacy direct opacity edit at free tick",
            "track-keyframe",
            tick=12,
            track=HALO_TRACK,
            value=0.5,
        )

        public = with_deny(document, "set_keyframe_value", HALO_TRACK)
        assert rig.action("open", document=public)["document"] == public
        record(
            "public set-keyframe-value deny", "track-keyframe", tick=24, track=HALO_TRACK, value=0.5
        )

        for intent, target in (("add_keyframe", HALO_TRACK), ("create_style_track", FACE)):
            denied = with_deny(document, intent, target)
            record("public open with " + intent, "open", document=denied)
        try:
            RevisionStore.create(with_deny(document, "create_style_track", FACE))
        except ValueError as exc:
            log("Core definition rejects create_style_track deny", error=str(exc))
        else:
            raise AssertionError("Core unexpectedly recognizes create_style_track in a deny record")

        added = add_halo_transaction()
        observe_deny(
            "Core-only add-keyframe deny", with_deny(document, "add_keyframe", HALO_TRACK), added
        )
        created = create_face_transaction(document)
        observe_deny(
            "Core-only wildcard deny blocks atomic first key",
            with_deny(document, "add_keyframe", "*"),
            created,
        )

        # A non-unit source Style makes the first-key default observable.
        varied = deepcopy(document)
        style_of(varied, FACE)["opacity"] = 0.625
        for interpolation in ("linear", "ease-in-out"):
            transaction = create_face_transaction(varied, interpolation)
            candidate = inspect_value(transaction, varied)
            track = r6.track_by_id(candidate, FACE_TRACK)
            motion = MotionEvaluator(candidate)
            log(
                "Core atomic opacity Track fixture",
                intents=resolve_transaction_intents(transaction),
                interpolation=track["interpolation"],
                keyframes=track["keyframes"],
                sample_at_48=style_of(motion.sample_document(48), FACE)["opacity"],
                unchanged_presentation=candidate["presentation"] == varied["presentation"],
            )

        candidate = inspect_value(added, document)
        log(
            "Core halo insertion fixture",
            keyframe=key_at(r6.track_by_id(candidate, HALO_TRACK), 12),
        )
    finally:
        rig.doCleanups()


if __name__ == "__main__":
    probe_baseline()
