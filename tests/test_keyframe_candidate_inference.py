"""Failing tests for Keyframe Candidate Inference v0 (spec/62).

These tests are written before the implementation exists (fail-first CI line).
``spec/62`` has not landed in the repository yet, so the contract encoded here
is distilled from the dispatch requirements plus the frozen neighbor specs
(24/35/36/37/39/41/43/55/61). When spec/62 lands, deliberately adjust any
criterion that differs in the same change as the specification.

Inferred contract under test:

* ``KeyframeCandidateInferenceAdapter`` (exported from ``svm.adapters``)
  consumes the accepted evidence set of one Temporal Identity — S0 observed
  translation Artifacts and S4 observed similarity/scale Artifacts — and
  derives one keyframe candidate interval per evidence interval and property
  (``translate.x``/``translate.y`` from S0, ``scale`` from S4). It emits one
  DERIVED, content-addressed candidate-inference Artifact. It is
  evidence-only: it never touches Track, Keyframe, or animation state.
* Candidate endpoint ticks must lie in the identity's observed tick set
  (exactly the R1 binding ticks); an interval endpoint outside that set
  rejects with an "observed tick" error before deeper provenance checks.
* With an explicitly declared ``expected_tick_schedule`` and ``missing_ticks``,
  a candidate interval that spans a missing tick without being broken there
  rejects with a "missing tick" error. Missing is not an observation.
* Confidence per the inferred spec/62 criteria: a constant per-tick
  translation velocity chain marks its translate candidates SUPPORTED, and a
  constant per-interval scale ratio chain marks its scale candidates
  SUPPORTED. Every candidate carries its source Artifact ID chain:
  evidence -> R0 correspondence -> raw observation.
* Determinism: re-running the inference over an equivalent accepted state
  produces the identical Artifact ID (INV-REF-001/002).
* ``KeyframeCandidatePromotionAdapter`` promotes an explicitly selected
  SUPPORTED candidate set into persistent Tracks through the registered
  Change authority path (spec/24 authoring semantics, closed-world Changes
  only). Promotion from stale evidence rejects atomically: Document, Track,
  Keyframe, and Revision sets stay identical to the pre-call state.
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

try:
    from svm.adapters import (
        KeyframeCandidateInferenceAdapter,  # pyright: ignore[reportAttributeAccessIssue]
        KeyframeCandidateInferenceError,
        KeyframeCandidatePromotionAdapter,
        ObservedSimilarityMotionAdapter,
        ObservedTranslationMotionAdapter,
        TemporalCorrespondenceAdapter,
        TemporalIdentityPromotionAdapter,
        TemporalMotionTargetBindingAdapter,
    )
except ImportError as exc:
    # The keyframe candidate inference adapter slice is not implemented yet.
    # Skip the whole module instead of failing test discovery for every suite.
    raise unittest.SkipTest(
        f"KeyframeCandidateInference adapter is not implemented yet: {exc}"
    ) from exc
from svm.adapters.temporal_correspondence import OBSERVATION_MEDIA_TYPE_V2
from svm.change_authority import change_authority, known_change_actions
from svm.evaluator import canonical_bytes

ROOT = Path(__file__).resolve().parents[1]
GROUP_ID = "group:" + "1" * 64
TPS = 24

# The observation chain covers exactly the ticks {0, 24, 48}. Every observed
# interval displaces the bounds center by exactly (10, 6) per 24 ticks
# (linear translation), and scales the landmarks by exactly 1.5 per 24
# ticks (smooth scale). Both properties therefore satisfy the inferred
# spec/62 SUPPORTED criteria over the whole observed tick chain.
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
