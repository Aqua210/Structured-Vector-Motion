"""R9 Demo 002 fixture and released Studio/Core observations (Spec 33)."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any
from xml.etree import ElementTree

import studio_style_opacity_r8_fixtures as opacity
import test_studio_group_keyframes_r6 as r6

from svm import (
    AddKeyframeChange,
    CreateStyleTrackChange,
    MotionEvaluator,
    RevisionStore,
    SetKeyframeValueChange,
    Transaction,
)
from svm.change_authority import resolve_transaction_intents
from svm.proposals import Proposal, ProposalAcceptor, ProposalPolicyError
from svm.studio import ACTOR

FACE = opacity.FACE
BODY = "entity:a-body"
BODY_TRACK = "track:a-body-fill"
FACE_TRACK = "track:r9-fixture-face-fill"
FACE_KEY = "keyframe:r9-fixture-face-fill-0"
BODY_ADDED_KEY = "keyframe:r9-fixture-body-fill-24"
BODY_EDIT_KEY = "keyframe:a-body-fill-0048"
DEMO = opacity.DEMO
demo_document = opacity.demo_document
style_of = opacity.style_of


def entity_svg(svg: str, entity: str) -> ElementTree.Element:
    root = ElementTree.fromstring(svg)
    assert root.get("data-svm-quality") == "FINAL"
    return next(node for node in root.iter() if node.get("data-svm-entity") == entity)


def with_deny(document: dict[str, Any], action: str, target: str) -> dict[str, Any]:
    denied = opacity.with_deny(document, action, target)
    denied["edit_permissions"][-1]["id"] = "permission:r9-fixture-deny"
    return denied


def create_face_transaction(document: dict[str, Any], value: str) -> Transaction:
    timebase = document["animation"]["timebase"]["ticks_per_second"]
    return Transaction(
        "transaction:r9-fixture-create-face-fill",
        (
            CreateStyleTrackChange(FACE_TRACK, FACE, "fill", timebase, "hold"),
            AddKeyframeChange(FACE_TRACK, FACE_KEY, 0, value),
        ),
    )


def add_body_transaction(value: str) -> Transaction:
    return Transaction(
        "transaction:r9-fixture-add-body-fill",
        (AddKeyframeChange(BODY_TRACK, BODY_ADDED_KEY, 24, value),),
    )


def edit_body_transaction(value: str) -> Transaction:
    return Transaction(
        "transaction:r9-fixture-edit-body-fill",
        (SetKeyframeValueChange(BODY_TRACK, BODY_EDIT_KEY, value),),
    )


def probe_baseline() -> None:
    """Record released API behavior and Core fixtures before R9 protocol is frozen."""
    rig = r6.StudioGroupKeyframesR6Test()
    rig.setUp()

    def log(case: str, **facts: Any) -> None:
        print(json.dumps({"case": case, **facts}, ensure_ascii=False))

    def observe(case: str, action: str, tick: int = 0, **fields: Any) -> None:
        before = rig.snapshot(tick)
        result, body = rig.request(
            {"revision": before[0]["revision"], "action": action, "tick": tick, **fields}
        )
        rig.assert_unchanged(before)
        log(case, status=result, error=body.get("error"), unchanged=True)

    def candidate(document: dict[str, Any], transaction: Transaction) -> dict[str, Any]:
        store = RevisionStore.create(document)
        head = store.head
        assert head is not None
        proposed = Proposal("proposal:r9-fixture", head, ACTOR, transaction)
        result = ProposalAcceptor().validate(store, proposed)
        assert store.head == head and len(store.revisions) == 1
        assert store.get_document(head) == document
        return result

    def observe_deny(document: dict[str, Any], transaction: Transaction) -> None:
        store = RevisionStore.create(document)
        head = store.head
        assert head is not None
        proposed = Proposal("proposal:r9-fixture-deny", head, ACTOR, transaction)
        try:
            ProposalAcceptor().accept(store, proposed)
        except ProposalPolicyError as exc:
            assert store.head == head and len(store.revisions) == 1
            assert store.get_document(head) == document
            log(
                "Core Policy deny", intents=resolve_transaction_intents(transaction), error=str(exc)
            )
        else:
            raise AssertionError("Denied transaction unexpectedly accepted")

    try:
        document = demo_document()
        rig.action("open", document=document)
        body = r6.track_by_id(document, BODY_TRACK)
        assert body["value_type"] == "color" and body["interpolation"] == "hold"
        assert not any(key["tick"] == 24 for key in body["keyframes"])
        assert not any(
            track["target"] == {"entity": FACE, "property": "fill"}
            for track in document["animation"]["content"]
        )
        log("Demo 002 fixture", face=style_of(document, FACE), body_track=body)
        ticks = (0, 23, 24, 47, 48, 49, 167, 168, 192)
        for tick in ticks:
            state = rig.state(tick)
            rendered = entity_svg(state["svg"], BODY)
            log(
                "Released hold",
                tick=tick,
                sample=state["motionValues"][BODY_TRACK],
                svg=rendered.get("fill"),
            )
        for action in ("track-keyframe", "preview-keyframe"):
            observe(
                "Released numeric route on color Track",
                action,
                tick=48,
                track=BODY_TRACK,
                value="#010203",
            )

        public = with_deny(document, "set_keyframe_value", BODY_TRACK)
        assert rig.action("open", document=public)["document"] == public
        for action in ("add_keyframe", "create_style_track"):
            observe(
                "Released public open with deny", "open", document=with_deny(document, action, "*")
            )
        observe_deny(public, edit_body_transaction("none"))
        observe_deny(
            with_deny(document, "add_keyframe", BODY_TRACK), add_body_transaction("#01020380")
        )
        observe_deny(
            with_deny(document, "add_keyframe", "*"), create_face_transaction(document, "none")
        )

        varied = deepcopy(document)
        style_of(varied, FACE)["fill"] = "#a1B2c380"
        for color in ("none", "#abcdef", "#01020380", style_of(varied, FACE)["fill"]):
            result = candidate(varied, create_face_transaction(varied, color))
            assert result["presentation"] == varied["presentation"]
            assert result["construction"] == varied["construction"]
            track = r6.track_by_id(result, FACE_TRACK)
            sampled = MotionEvaluator(result).sample_document(48)
            log(
                "Core atomic fill creation",
                color=color,
                track=track,
                held=style_of(sampled, FACE)["fill"],
            )

        added = candidate(document, add_body_transaction("#01020380"))
        edited = candidate(added, edit_body_transaction("none"))
        assert edited["presentation"] == document["presentation"]
        assert edited["construction"] == document["construction"]
        motion = MotionEvaluator(edited)
        log(
            "Core add and edit hold samples",
            samples={tick: style_of(motion.sample_document(tick), BODY)["fill"] for tick in ticks},
        )
    finally:
        rig.doCleanups()


if __name__ == "__main__":
    probe_baseline()
