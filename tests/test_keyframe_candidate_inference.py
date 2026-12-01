"""Executable proof for Keyframe Candidate Inference v0.1 (spec/62).

The fixture is built only from frozen adapters over
``examples/022-group-transform.svm.json``: two observed intervals ``(0, 24)``
and ``(24, 48)`` with constant per-tick displacement ``(10, 6)`` and constant
interval scale ratio ``1.5``.

Contract under test, by spec/62 section:

* Status and boundary — inference is evidence-only: acceptance appends one
  DERIVED inference Artifact to ``references`` and every other Document
  section, including ``animation.content``, is unchanged.
* Identity — ``candidate_id`` is the canonical hash of property, endpoint
  ticks, Temporal Identity ID, value, and the ``source_artifact_ids`` chain
  ``(evidence, R0 correspondence, raw observation)``.
* Observed-tick discipline — endpoint ticks must lie in the identity's exact
  binding tick set (``observed tick`` error); ``expected_tick_schedule`` and
  ``missing_ticks`` SHALL be supplied together; an interval spanning a
  declared missing tick rejects with a ``missing tick`` error.
* Confidence — ``translate.x``/``translate.y`` are SUPPORTED iff per-tick
  velocity is constant across every observed interval; ``scale`` is
  SUPPORTED iff every contributing S4 interval is SUPPORTED with one constant
  interval ratio.
* Explicit promotion — only explicitly selected SUPPORTED candidates are
  promoted, anchored to the bound Group's static ``transform`` baseline,
  through the registered Change authority only (Create/Add/Verify); a stale
  promotion rejects atomically.
* Invariants and red lines — INV-REF-001/002 determinism, INV-PROP-001/002
  proposal discipline, INV-TXN-001 atomicity; evidence is not authorization.
"""

from __future__ import annotations

import copy
import hashlib
import json
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from svm import (
    AdapterRequest,
    AppendReferencesChange,
    ArtifactKind,
    ArtifactStore,
    GeneratorProvenance,
    Proposal,
    ProposalAcceptor,
    ProposalConflictError,
    RevisionStore,
    SetGroupTransformChange,
    Transaction,
)
from svm.adapters import (
    KeyframeCandidateInferenceAdapter,
    KeyframeCandidateInferenceError,
    KeyframeCandidatePromotionAdapter,
    KeyframeCandidatePromotionError,
    ObservedSimilarityMotionAdapter,
    ObservedTranslationMotionAdapter,
    TemporalCorrespondenceAdapter,
    TemporalIdentityPromotionAdapter,
    TemporalMotionTargetBindingAdapter,
)
from svm.adapters.temporal_correspondence import OBSERVATION_MEDIA_TYPE_V2
from svm.change_authority import change_authority, known_change_actions
from svm.evaluator import DocumentError, canonical_bytes

ROOT = Path(__file__).resolve().parents[1]
GROUP_ID = "group:" + "1" * 64
TPS = 24

# The observation chain covers exactly the ticks {0, 24, 48}. Every observed
# interval displaces the bounds center by exactly (10, 6) per 24 ticks
# (linear translation), and scales the landmarks by exactly 1.5 per 24
# ticks (smooth scale). Both properties therefore satisfy the spec/62
# Confidence SUPPORTED criteria over the whole observed tick chain.
POINTS: dict[int, list[list[float]]] = {
    0: [[10.0, 10.0], [20.0, 10.0], [10.0, 20.0]],
    24: [[17.5, 13.5], [32.5, 13.5], [17.5, 28.5]],
    48: [[23.75, 15.75], [46.25, 15.75], [23.75, 38.25]],
}
INTERVALS = ((0, 24), (24, 48))


def landmark_primitive(observation_id: str, points: list[list[float]]) -> dict[str, Any]:
    return {
        "observation_id": observation_id,
        "primitive_type": "path",
        "bounds": [
            min(point[0] for point in points),
            min(point[1] for point in points),
            max(point[0] for point in points),
            max(point[1] for point in points),
        ],
        "fill": "#FF0000",
        "geometry": {
            "type": "ordered-landmarks",
            "points": points,
            "rotation_symmetry": "continuous",
        },
    }


@dataclass(frozen=True)
class EvidenceFixture:
    store: RevisionStore
    artifacts: ArtifactStore
    identity_id: str
    binding_id: str
    observation_ids: dict[tuple[int, int], str]
    r0_ids: dict[tuple[int, int], str]
    s0_ids: dict[tuple[int, int], str]
    s4_ids: dict[tuple[int, int], str]


def build_evidence() -> EvidenceFixture:
    """Build the accepted linear-translation + smooth-scale evidence set.

    Uses only the frozen existing adapters (R0/R1/S0/S4/binding) over the
    ``022-group-transform`` example, so the fixture itself is valid today.
    """
    document = json.loads(
        (ROOT / "examples" / "022-group-transform.svm.json").read_text(encoding="utf-8")
    )
    store = RevisionStore.create(document)
    artifacts = ArtifactStore()

    def import_observations(frames: dict[int, str]) -> str:
        payload = {
            "schema_version": "svm-primitive-observations-0.2",
            "canvas": [200, 200],
            "frames": [
                {"tick": tick, "primitives": [landmark_primitive(name, POINTS[tick])]}
                for tick, name in sorted(frames.items())
            ],
        }
        return artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=OBSERVATION_MEDIA_TYPE_V2,
            kind=ArtifactKind.REFERENCE,
            provenance={"provider": "keyframe-candidate-fixture@0.1"},
        ).artifact_id

    def accept(proposal: Any) -> str:
        ProposalAcceptor().accept(store, proposal, artifacts)
        return proposal.preview_artifacts[0].artifact_id

    def candidates_of(artifact_id: str) -> list[dict[str, Any]]:
        return json.loads(artifacts.get(artifact_id).content)["candidates"]

    observation_ids: dict[tuple[int, int], str] = {
        (0, 24): import_observations({0: "observation:a", 24: "observation:b"}),
        (24, 48): import_observations({24: "observation:b", 48: "observation:c"}),
    }
    r0_ids: dict[tuple[int, int], str] = {}
    s0_ids: dict[tuple[int, int], str] = {}
    s4_ids: dict[tuple[int, int], str] = {}
    identity_id = ""
    for pair in INTERVALS:
        r0_id = accept(
            TemporalCorrespondenceAdapter().propose(
                AdapterRequest.from_store(
                    store, store.head, ("document",), artifact_ids=(observation_ids[pair],)
                ),
                artifacts,
            )
        )
        candidate = candidates_of(r0_id)[0]
        if candidate["status"] != "SUPPORTED":
            raise AssertionError(f"fixture R0 candidate for {pair} is not SUPPORTED")
        promotion = TemporalIdentityPromotionAdapter().propose(
            AdapterRequest.from_store(
                store,
                store.head,
                ("document",),
                artifact_ids=(r0_id,),
                options={"inference_ids": [candidate["inference_id"]]},
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, promotion, artifacts)
        identity_id = promotion.preview.temporal_identities[0].stable_identity_id
        r0_ids[pair] = r0_id
        s0_ids[pair] = accept(
            ObservedTranslationMotionAdapter().propose(
                AdapterRequest.from_store(
                    store,
                    store.head,
                    ("document",),
                    artifact_ids=(r0_id,),
                    options={
                        "temporal_identity_id": identity_id,
                        "inference_ids": [candidate["inference_id"]],
                    },
                ),
                artifacts,
            )
        )
        s4_ids[pair] = accept(
            ObservedSimilarityMotionAdapter().propose(
                AdapterRequest.from_store(
                    store,
                    store.head,
                    ("document",),
                    artifact_ids=(observation_ids[pair], r0_id),
                    options={
                        "temporal_identity_id": identity_id,
                        "inference_ids": [candidate["inference_id"]],
                    },
                ),
                artifacts,
            )
        )
    binding = TemporalMotionTargetBindingAdapter().propose(
        AdapterRequest.from_store(
            store,
            store.head,
            ("document",),
            options={"temporal_identity_id": identity_id, "group_id": GROUP_ID},
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, binding, artifacts)
    identity_bindings = [
        item
        for item in store.get_document(store.head).get("temporal_identities", [])
        if item.get("id") == identity_id
    ]
    if len(identity_bindings) != 1 or {
        binding["tick"] for binding in identity_bindings[0]["bindings"]
    } != {0, 24, 48}:
        raise AssertionError("fixture identity must bind exactly the observed ticks")
    return EvidenceFixture(
        store=store,
        artifacts=artifacts,
        identity_id=identity_id,
        binding_id=binding.preview.motion_target_bindings[0].binding_id,
        observation_ids=observation_ids,
        r0_ids=r0_ids,
        s0_ids=s0_ids,
        s4_ids=s4_ids,
    )


class KeyframeCandidateInferenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = build_evidence()
        self.store = self.fixture.store
        self.artifacts = self.fixture.artifacts
        self.identity_id = self.fixture.identity_id
        self.binding_id = self.fixture.binding_id

    # -- helpers ---------------------------------------------------------

    def store_state(self) -> tuple[Any, dict[str, Any], int]:
        return (
            self.store.head,
            self.store.get_document(self.store.head),
            len(self.store.revisions),
        )

    def inference_request(self, **options: Any) -> AdapterRequest:
        merged: dict[str, Any] = {"temporal_identity_id": self.identity_id}
        merged.update(options)
        return AdapterRequest.from_store(
            self.store,
            self.store.head,
            ("document",),
            artifact_ids=(
                self.fixture.s0_ids[(0, 24)],
                self.fixture.s0_ids[(24, 48)],
                self.fixture.s4_ids[(0, 24)],
                self.fixture.s4_ids[(24, 48)],
            ),
            options=merged,
        )

    def accept_inference(self) -> str:
        proposal = KeyframeCandidateInferenceAdapter().propose(
            self.inference_request(), self.artifacts
        )
        ProposalAcceptor().accept(self.store, proposal, self.artifacts)
        return proposal.preview_artifacts[0].artifact_id

    def candidates_of(self, artifact_id: str) -> list[dict[str, Any]]:
        return json.loads(self.artifacts.get(artifact_id).content)["candidates"]

    def promotion_request(
        self, inference_artifact_id: str, candidate_ids: list[str]
    ) -> AdapterRequest:
        return AdapterRequest.from_store(
            self.store,
            self.store.head,
            ("document",),
            artifact_ids=(inference_artifact_id,),
            options={
                "motion_target_binding_id": self.binding_id,
                "candidate_ids": candidate_ids,
                "ticks_per_second": TPS,
            },
        )

    def advance_head_with_group_edit(self) -> None:
        transform = copy.deepcopy(
            self.store.get_document(self.store.head)["groups"][0]["transform"]
        )
        transform["translate"] = [7, 9]
        ProposalAcceptor().accept(
            self.store,
            Proposal(
                "proposal:advance-head-before-stale-promotion",
                self.store.head,
                GeneratorProvenance("editor:group-transform", "0.1", "svm-core", "0.1"),
                Transaction(
                    "transaction:advance-head-before-stale-promotion",
                    (SetGroupTransformChange(GROUP_ID, transform),),
                ),
            ),
        )

    def forge_s0_with_target_tick(self, new_target_tick: int) -> str:
        """Re-canonicalize one accepted S0 interval with an unobserved endpoint."""
        original = self.artifacts.get(self.fixture.s0_ids[(24, 48)])
        payload = json.loads(original.content)
        interval = payload["intervals"][0]
        content = {key: value for key, value in interval.items() if key != "interval_id"}
        content["target_tick"] = new_target_tick
        payload["intervals"][0] = {
            "interval_id": "observed-motion-interval:"
            + hashlib.sha256(canonical_bytes(content)).hexdigest(),
            **content,
        }
        forged = self.artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=original.media_type,
            kind=original.kind,
            provenance=original.provenance,
        )
        self.store.commit(
            self.store.head,
            Transaction(
                "transaction:accept-forged-s0-evidence",
                (AppendReferencesChange((forged.document_reference(),)),),
            ),
        )
        return forged.artifact_id

    # -- 1. positive: candidate derivation --------------------------------

    def test_supported_candidates_match_ticks_chain_and_confidence(self) -> None:
        before = self.store_state()
        proposal = KeyframeCandidateInferenceAdapter().propose(
            self.inference_request(), self.artifacts
        )
        self.assertEqual(self.store_state(), before)
        self.assertEqual(len(proposal.preview_artifacts), 1)
        artifact = proposal.preview_artifacts[0]
        snapshot = self.artifacts.get(artifact.artifact_id)
        self.assertEqual(snapshot.kind, ArtifactKind.DERIVED)
        self.assertRegex(snapshot.media_type, "keyframe-candidate-inference")
        payload = json.loads(snapshot.content)
        self.assertEqual(payload["temporal_identity_id"], self.identity_id)
        candidates = payload["candidates"]
        self.assertTrue(candidates)
        self.assertEqual(len({item["candidate_id"] for item in candidates}), len(candidates))
        # spec/62 confidence: the linear translation chain and the smooth
        # scale chain are SUPPORTED over every observed interval.
        self.assertEqual({item["status"] for item in candidates}, {"SUPPORTED"})
        by_property: dict[str, set[tuple[int, int]]] = {}
        for item in candidates:
            by_property.setdefault(item["property"], set()).add(
                (item["source_tick"], item["target_tick"])
            )
        self.assertEqual(
            by_property,
            {
                "translate.x": set(INTERVALS),
                "translate.y": set(INTERVALS),
                "scale": set(INTERVALS),
            },
        )
        # source Artifact ID chain: evidence -> R0 correspondence -> raw observation
        for item in candidates:
            pair = (item["source_tick"], item["target_tick"])
            evidence_id, correspondence_id, observation_id = item["source_artifact_ids"]
            expected_evidence = (
                self.fixture.s4_ids[pair]
                if item["property"] == "scale"
                else self.fixture.s0_ids[pair]
            )
            self.assertEqual(evidence_id, expected_evidence)
            self.assertEqual(correspondence_id, self.fixture.r0_ids[pair])
            self.assertEqual(observation_id, self.fixture.observation_ids[pair])

    def test_inference_artifact_id_is_deterministic_across_runs(self) -> None:
        first = KeyframeCandidateInferenceAdapter().propose(
            self.inference_request(), self.artifacts
        )
        second = KeyframeCandidateInferenceAdapter().propose(
            self.inference_request(), self.artifacts
        )
        self.assertEqual(
            second.preview_artifacts[0].artifact_id, first.preview_artifacts[0].artifact_id
        )
        # A fully independent run over an identical accepted state reproduces
        # the same content-addressed Artifact ID.
        independent = build_evidence()
        third = KeyframeCandidateInferenceAdapter().propose(
            AdapterRequest.from_store(
                independent.store,
                independent.store.head,
                ("document",),
                artifact_ids=(
                    independent.s0_ids[(0, 24)],
                    independent.s0_ids[(24, 48)],
                    independent.s4_ids[(0, 24)],
                    independent.s4_ids[(24, 48)],
                ),
                options={"temporal_identity_id": independent.identity_id},
            ),
            independent.artifacts,
        )
        self.assertEqual(
            third.preview_artifacts[0].artifact_id, first.preview_artifacts[0].artifact_id
        )

    # -- 2. negative: fail-closed and evidence-only ------------------------

    def test_candidate_outside_observed_tick_set_is_rejected(self) -> None:
        forged = self.forge_s0_with_target_tick(36)
        before = self.store_state()
        request = AdapterRequest.from_store(
            self.store,
            self.store.head,
            ("document",),
            artifact_ids=(
                self.fixture.s0_ids[(0, 24)],
                forged,
                self.fixture.s4_ids[(0, 24)],
                self.fixture.s4_ids[(24, 48)],
            ),
            options={"temporal_identity_id": self.identity_id},
        )
        with self.assertRaisesRegex(KeyframeCandidateInferenceError, "observed tick"):
            KeyframeCandidateInferenceAdapter().propose(request, self.artifacts)
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_subset_s0_s4_evidence_is_rejected(self) -> None:
        # spec/62 Confidence judges each property over every observed interval
        # of the identity. Evidence for only (0, 24) must never be reported as
        # a full-chain SUPPORTED verdict.
        before = self.store_state()
        request = AdapterRequest.from_store(
            self.store,
            self.store.head,
            ("document",),
            artifact_ids=(
                self.fixture.s0_ids[(0, 24)],
                self.fixture.s4_ids[(0, 24)],
            ),
            options={"temporal_identity_id": self.identity_id},
        )
        with self.assertRaisesRegex(KeyframeCandidateInferenceError, "complete S0/S4 evidence set"):
            KeyframeCandidateInferenceAdapter().propose(request, self.artifacts)
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_interval_skipping_bound_tick_is_rejected(self) -> None:
        # spec/62 Observed-tick discipline: 0 -> 48 skips the bound tick 24.
        # Even when the full per-interval evidence is also supplied, an
        # overlapping skip interval is not an observed interval of the identity.
        original = self.artifacts.get(self.fixture.s0_ids[(0, 24)])
        payload = json.loads(original.content)
        interval = dict(payload["intervals"][0])
        interval.pop("interval_id", None)
        interval["target_tick"] = 48
        interval["target_observation_id"] = "observation:c"
        payload["intervals"][0] = {
            "interval_id": "observed-motion-interval:"
            + hashlib.sha256(canonical_bytes(interval)).hexdigest(),
            **interval,
        }
        forged = self.artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=original.media_type,
            kind=original.kind,
            provenance=original.provenance,
        )
        self.store.commit(
            self.store.head,
            Transaction(
                "transaction:accept-forged-skip-s0-evidence",
                (AppendReferencesChange((forged.document_reference(),)),),
            ),
        )
        before = self.store_state()
        request = AdapterRequest.from_store(
            self.store,
            self.store.head,
            ("document",),
            artifact_ids=(
                self.fixture.s0_ids[(0, 24)],
                self.fixture.s0_ids[(24, 48)],
                forged.artifact_id,
                self.fixture.s4_ids[(0, 24)],
                self.fixture.s4_ids[(24, 48)],
            ),
            options={"temporal_identity_id": self.identity_id},
        )
        with self.assertRaisesRegex(KeyframeCandidateInferenceError, "complete S0/S4 evidence set"):
            KeyframeCandidateInferenceAdapter().propose(request, self.artifacts)
        self.assertEqual(self.store_state(), before)

    def test_interval_spanning_missing_tick_without_break_is_rejected(self) -> None:
        before = self.store_state()
        request = self.inference_request(
            expected_tick_schedule=[0, 12, 24, 36, 48],
            missing_ticks=[12, 36],
        )
        with self.assertRaisesRegex(KeyframeCandidateInferenceError, "missing tick"):
            KeyframeCandidateInferenceAdapter().propose(request, self.artifacts)
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_partial_gap_declaration_is_rejected(self) -> None:
        # spec/62 Observed-tick discipline: expected_tick_schedule and
        # missing_ticks SHALL be supplied together.
        before = self.store_state()
        with self.assertRaisesRegex(
            KeyframeCandidateInferenceError,
            "both expected_tick_schedule and missing_ticks",
        ):
            KeyframeCandidateInferenceAdapter().propose(
                self.inference_request(expected_tick_schedule=[0, 12, 24, 36, 48]),
                self.artifacts,
            )
        with self.assertRaisesRegex(
            KeyframeCandidateInferenceError,
            "both expected_tick_schedule and missing_ticks",
        ):
            KeyframeCandidateInferenceAdapter().propose(
                self.inference_request(missing_ticks=[12]), self.artifacts
            )
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_stale_evidence_promotion_is_rejected_atomically(self) -> None:
        inference_id = self.accept_inference()
        candidates = [
            item for item in self.candidates_of(inference_id) if item["status"] == "SUPPORTED"
        ]
        promotion = KeyframeCandidatePromotionAdapter().propose(
            self.promotion_request(inference_id, [item["candidate_id"] for item in candidates]),
            self.artifacts,
        )
        self.advance_head_with_group_edit()
        before = self.store_state()
        with self.assertRaisesRegex(ProposalConflictError, "does not match head"):
            ProposalAcceptor().accept(self.store, promotion, self.artifacts)
        self.assertEqual(self.store_state(), before)
        document = self.store.get_document(self.store.head)
        self.assertEqual(document["animation"]["content"], [])

    def test_promotion_rejects_empty_or_duplicate_candidate_selection(self) -> None:
        # spec/62 Explicit promotion: candidate_ids SHALL be an explicit
        # non-empty unique selection.
        inference_id = self.accept_inference()
        candidate_id = [
            item["candidate_id"]
            for item in self.candidates_of(inference_id)
            if item["status"] == "SUPPORTED"
        ][0]
        before = self.store_state()
        with self.assertRaisesRegex(KeyframeCandidatePromotionError, "non-empty unique"):
            KeyframeCandidatePromotionAdapter().propose(
                self.promotion_request(inference_id, []), self.artifacts
            )
        with self.assertRaisesRegex(KeyframeCandidatePromotionError, "non-empty unique"):
            KeyframeCandidatePromotionAdapter().propose(
                self.promotion_request(inference_id, [candidate_id, candidate_id]),
                self.artifacts,
            )
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_promotion_requires_chain_to_start_at_first_observed_tick(self) -> None:
        # spec/62 Explicit promotion: the static baseline is the pose at the
        # identity's first observed tick. A later-starting chain would silently
        # reinterpret the baseline at tick 24 and lose the first accumulation.
        inference_id = self.accept_inference()
        candidates = [
            item
            for item in self.candidates_of(inference_id)
            if item["status"] == "SUPPORTED" and item["source_tick"] == 24
        ]
        self.assertEqual(len(candidates), 3)
        before = self.store_state()
        with self.assertRaisesRegex(KeyframeCandidatePromotionError, "first observed tick"):
            KeyframeCandidatePromotionAdapter().propose(
                self.promotion_request(inference_id, [item["candidate_id"] for item in candidates]),
                self.artifacts,
            )
        self.assertEqual(self.store_state(), before)
        self.assertEqual(self.store.get_document(self.store.head)["animation"]["content"], [])

    def test_verify_rejects_stale_group_or_binding(self) -> None:
        # spec/62 Explicit promotion: the Verify Change re-checks the captured
        # Motion Target Binding and Group baseline before applying.
        inference_id = self.accept_inference()
        candidates = [
            item for item in self.candidates_of(inference_id) if item["status"] == "SUPPORTED"
        ]
        promotion = KeyframeCandidatePromotionAdapter().propose(
            self.promotion_request(inference_id, [item["candidate_id"] for item in candidates]),
            self.artifacts,
        )
        verify = promotion.transaction.changes[-1]
        stale_group = copy.deepcopy(self.store.get_document(self.store.head))
        group = next(item for item in stale_group["groups"] if item["id"] == GROUP_ID)
        group["transform"]["translate"] = [7, 9]
        with self.assertRaisesRegex(DocumentError, "STALE_GROUP"):
            verify.apply(stale_group)
        stale_binding = copy.deepcopy(self.store.get_document(self.store.head))
        binding = next(
            item
            for item in stale_binding["motion_target_bindings"]
            if item["id"] == self.binding_id
        )
        binding["target"]["group_id"] = "group:" + "2" * 64
        with self.assertRaisesRegex(DocumentError, "STALE_MOTION_TARGET_BINDING"):
            verify.apply(stale_binding)

    def test_inference_is_evidence_only(self) -> None:
        before = self.store_state()
        baseline = before[1]
        proposal = KeyframeCandidateInferenceAdapter().propose(
            self.inference_request(), self.artifacts
        )
        self.assertEqual(self.store_state(), before)
        revision = ProposalAcceptor().accept(self.store, proposal, self.artifacts)
        accepted = self.store.get_document(revision.revision_id)
        inference_id = proposal.preview_artifacts[0].artifact_id
        self.assertIn(inference_id, {item["id"] for item in accepted["references"]})
        self.assertEqual(len(accepted["references"]), len(baseline["references"]) + 1)
        self.assertEqual(len(self.store.revisions), before[2] + 1)
        self.assertEqual(set(accepted.keys()), set(baseline.keys()))
        for section in baseline:
            if section != "references":
                self.assertEqual(accepted[section], baseline[section])
        self.assertEqual(accepted["animation"]["content"], [])

    # -- 3. promotion: explicit selection -> registered Change -------------

    def test_explicit_supported_candidate_promotion_creates_tracks_via_registered_changes(
        self,
    ) -> None:
        inference_id = self.accept_inference()
        candidates = [
            item for item in self.candidates_of(inference_id) if item["status"] == "SUPPORTED"
        ]
        self.assertEqual(len(candidates), 6)
        before = self.store_state()
        promotion = KeyframeCandidatePromotionAdapter().propose(
            self.promotion_request(inference_id, [item["candidate_id"] for item in candidates]),
            self.artifacts,
        )
        self.assertEqual(self.store_state(), before)
        self.assertTrue(promotion.transaction.changes)
        for change in promotion.transaction.changes:
            self.assertIsNotNone(
                change_authority(change), f"Unregistered Change type {type(change).__name__}"
            )
        actions = {
            action
            for change in promotion.transaction.changes
            for action in change_authority(change).actions
        }
        self.assertTrue(actions)
        self.assertTrue(actions <= known_change_actions())
        revision = ProposalAcceptor().accept(self.store, promotion, self.artifacts)
        accepted = self.store.get_document(revision.revision_id)
        tracks = accepted["animation"]["content"]
        self.assertEqual(len(tracks), 3)
        by_property = {track["target"]["property"]: track for track in tracks}
        self.assertEqual(set(by_property), {"translate.x", "translate.y", "scale"})
        for track in tracks:
            self.assertEqual(track["target"]["group"], GROUP_ID)
        # Baseline-anchored accumulation over the linear translation and the
        # smooth scale evidence (frozen authoring math, spec/24 semantics).
        expected = {
            "translate.x": [(0, 2), (24, 12.0), (48, 22.0)],
            "translate.y": [(0, 3), (24, 9.0), (48, 15.0)],
            "scale": [(0, 2), (24, 3.0), (48, 4.5)],
        }
        for prop, keyframes in expected.items():
            self.assertEqual(
                [(item["tick"], item["value"]) for item in by_property[prop]["keyframes"]],
                keyframes,
            )


if __name__ == "__main__":
    unittest.main()
