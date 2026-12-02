from __future__ import annotations

import copy
import json
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from types import SimpleNamespace

from test_camera_consensus import ANCHORS, propose_consensus
from test_camera_consensus import documents as dense_documents
from test_repeated_frame_occurrences import GROUP, TARGET
from test_shared_camera_multi_object_recovery import observe_lineage, request

from svm import (
    ArtifactStore,
    MotionEvaluator,
    ProposalAcceptor,
    ProposalArtifactError,
    RevisionStore,
)
from svm.adapters import (
    GeometryTranslationTracksAdapter,
    MultiGapCameraCompensatedMotionAdapter,
    MultiGapTemporalIdentityPromotionAdapter,
    ObservedCameraSimilarityAdapter,
    ObservedCameraTracksAdapter,
    ObservedRotationTracksAdapter,
    ObservedScaleTracksAdapter,
    ObservedSimilarityMotionAdapter,
    ObservedTranslationMotionAdapter,
    SparseTemporalIdentityPromotionAdapter,
    SVGGeometryOccurrenceAdapter,
    TemporalCorrespondenceAdapter,
    TemporalIdentityPromotionAdapter,
    TemporalMotionTargetBindingAdapter,
)
from svm.adapters.camera_compensation import (
    CameraCompensatedMotionAdapter,
    CameraCompensationError,
)
from svm.adapters.multi_gap_camera_compensation import (
    MultiGapCompensationError,
    multi_gap_payloads,
)
from svm.adapters.multi_gap_observation import (
    MEDIA_TYPE as MULTI_GAP_POLICY_MEDIA_TYPE,
)
from svm.adapters.multi_gap_observation import (
    POLICY as MULTI_GAP_POLICY,
)
from svm.adapters.multi_gap_observation import (
    MultiGapObservationError,
    read_multi_gap_policy,
)
from svm.adapters.sparse_observation import MEDIA_TYPE as SPARSE_POLICY_MEDIA_TYPE
from svm.adapters.sparse_observation import read_policy as read_sparse_policy
from svm.adapters.temporal_correspondence import OBSERVATION_MEDIA_TYPE
from svm.evaluator import DocumentError, canonical_bytes
from svm.renderers import SVGRenderer, SVGRenderOptions
from svm.revisions import AppendReferencesChange, Transaction

SCHEDULE = (0, 12, 24, 36, 48)
MISSING = (12, 36)
OBSERVED = (0, 24, 48)
TOLERANCE = 3e-8


def documents():
    base, truth = dense_documents()
    for document, suffix in ((base, "base"), (truth, "truth")):
        document["document_id"] = "document:multi-gap-recovery-" + suffix
    values = {
        ("group", "translate.x"): (0, 0, 6, 6, 10),
        ("group", "translate.y"): (0, 0, -2, -2, 1),
        ("group", "rotation_degrees"): (10, 10, 25, 25, 35),
        ("group", "scale"): (1, 1, 1.2, 1.2, 1.1),
        ("camera", "position.x"): (0, 1, 2, 2, 4),
        ("camera", "position.y"): (0, -0.5, -1, -1, 0),
        ("camera", "rotation_degrees"): (0, 1, 3, 3, 6),
        ("camera", "scale"): (1, 1.01, 1.03, 1.03, 1.06),
    }
    for track in truth["animation"]["content"]:
        target = track["target"]
        kind = "group" if "group" in target else "camera"
        samples = values[(kind, target["property"])]
        track["keyframes"] = [
            {"id": f"keyframe:{track['id']}-{tick}", "tick": tick, "value": sample}
            for tick, sample in zip(SCHEDULE, samples, strict=True)
        ]
    return base, truth


def rendered_observations(truth):
    renderer = SVGRenderer(SVGRenderOptions(view_box=(0, 0, 200, 120)))
    result = []
    for tick in SCHEDULE:
        snapshot = copy.deepcopy(truth)
        if tick in MISSING:
            snapshot["presentation"]["render_stack"].remove(TARGET)
        result.append(renderer.render(MotionEvaluator(snapshot).evaluate(tick).scene).encode())
    return result


def target_lineage(store, artifacts, frames):
    geometry_ids, correspondence_ids, inference_ids = [], [], []
    for source, target, source_tick, target_tick in zip(
        frames[:-1], frames[1:], OBSERVED[:-1], OBSERVED[1:], strict=True
    ):
        geometry = SVGGeometryOccurrenceAdapter().propose(
            request(
                store,
                artifact_ids=tuple(dict.fromkeys((source.artifact_id, target.artifact_id))),
                options={
                    "source_svg_artifact_id": source.artifact_id,
                    "target_svg_artifact_id": target.artifact_id,
                    "source_tick": source_tick,
                    "target_tick": target_tick,
                    "shape_id": TARGET,
                },
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, geometry, artifacts)
        geometry_id = geometry.preview_artifacts[0].artifact_id
        geometry_ids.append(geometry_id)
        correspondence = TemporalCorrespondenceAdapter().propose(
            request(store, artifact_ids=(geometry_id,)), artifacts
        )
        ProposalAcceptor().accept(store, correspondence, artifacts)
        correspondence_id = correspondence.preview_artifacts[0].artifact_id
        candidates = json.loads(artifacts.get(correspondence_id).content)["candidates"]
        supported = [item for item in candidates if item["status"] == "SUPPORTED"]
        if len(supported) != 1:
            raise AssertionError("R2 synthetic target correspondence must be SUPPORTED")
        correspondence_ids.append(correspondence_id)
        inference_ids.append(supported[0]["inference_id"])
    return {
        "geometry_ids": tuple(geometry_ids),
        "correspondence_ids": tuple(correspondence_ids),
        "inference_ids": inference_ids,
    }


def prepare(*, camera_ticks=SCHEDULE):
    base, truth = documents()
    store, artifacts = RevisionStore.create(base), ArtifactStore()
    frames = [
        artifacts.import_bytes(content, media_type="image/svg+xml")
        for content in rendered_observations(truth)
    ]
    frames_by_tick = dict(zip(SCHEDULE, frames, strict=True))
    selected = [frames_by_tick[tick] for tick in camera_ticks]
    camera_ids = []
    for anchor in ANCHORS:
        lineage = observe_lineage(
            store,
            artifacts,
            selected,
            anchor,
            observation_adapter=SVGGeometryOccurrenceAdapter(),
            ticks=camera_ticks,
        )
        camera = ObservedCameraSimilarityAdapter().propose(
            request(
                store,
                artifact_ids=(lineage["similarity_id"],),
                options={"anchor_entity_id": anchor},
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, camera, artifacts)
        camera_ids.append(camera.preview_artifacts[0].artifact_id)
    consensus = propose_consensus(store, artifacts, camera_ids)
    ProposalAcceptor().accept(store, consensus, artifacts)
    camera_id = consensus.preview_artifacts[0].artifact_id
    target = target_lineage(store, artifacts, [frames_by_tick[t] for t in OBSERVED])
    promotion = MultiGapTemporalIdentityPromotionAdapter().propose(
        request(
            store,
            artifact_ids=target["correspondence_ids"],
            options={
                "inference_ids": list(target["inference_ids"]),
                "expected_tick_schedule": list(SCHEDULE),
                "missing_ticks": list(MISSING),
                "max_missing_occurrences": 2,
            },
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, promotion, artifacts)
    identity_id = promotion.preview.temporal_identity_id
    translation = ObservedTranslationMotionAdapter().propose(
        request(
            store,
            artifact_ids=target["correspondence_ids"],
            options={
                "temporal_identity_id": identity_id,
                "inference_ids": list(target["inference_ids"]),
            },
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, translation, artifacts)
    similarity = ObservedSimilarityMotionAdapter().propose(
        request(
            store,
            artifact_ids=(*target["geometry_ids"], *target["correspondence_ids"]),
            options={
                "temporal_identity_id": identity_id,
                "inference_ids": list(target["inference_ids"]),
            },
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, similarity, artifacts)
    inputs = (
        camera_id,
        translation.preview_artifacts[0].artifact_id,
        similarity.preview_artifacts[0].artifact_id,
        promotion.preview_artifacts[0].artifact_id,
    )
    options = {
        "anchor_entity_ids": list(ANCHORS),
        "target_temporal_identity_id": identity_id,
    }
    compensation = MultiGapCameraCompensatedMotionAdapter().propose(
        request(store, artifact_ids=inputs, options=options), artifacts
    )
    return SimpleNamespace(
        base=base,
        truth=truth,
        store=store,
        artifacts=artifacts,
        frames=frames,
        camera_id=camera_id,
        identity_id=identity_id,
        policy_id=promotion.preview_artifacts[0].artifact_id,
        policy=promotion,
        target=target,
        inputs=inputs,
        options=options,
        compensation=compensation,
    )


def author(state):
    store, artifacts = state.store, state.artifacts
    ProposalAcceptor().accept(store, state.compensation, artifacts)
    binding = TemporalMotionTargetBindingAdapter().propose(
        request(
            store,
            options={
                "temporal_identity_id": state.identity_id,
                "group_id": GROUP,
            },
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, binding, artifacts)
    binding_id = binding.preview.motion_target_bindings[0].binding_id
    proposals = []
    for adapter in (
        GeometryTranslationTracksAdapter(),
        ObservedRotationTracksAdapter(),
        ObservedScaleTracksAdapter(),
    ):
        proposal = adapter.propose(
            request(
                store,
                artifact_ids=(state.compensation.preview_artifacts[1].artifact_id,),
                options={"motion_target_binding_id": binding_id, "ticks_per_second": 12},
            ),
            artifacts,
        )
        proposals.append(proposal)
        ProposalAcceptor().accept(store, proposal, artifacts)
    camera = ObservedCameraTracksAdapter().propose(
        request(
            store,
            artifact_ids=(state.camera_id,),
            options={"camera_target": "presentation", "ticks_per_second": 12},
        ),
        artifacts,
    )
    ProposalAcceptor().accept(store, camera, artifacts)
    return proposals


def primitive_evidence(store, artifacts, pairs, *, ambiguous=False, tick_ids=None):
    correspondence_ids, inference_ids = [], []
    tick_ids = tick_ids or {tick: f"observation:tick-{tick}" for pair in pairs for tick in pair}
    for source_tick, target_tick in pairs:
        primitive = {
            "observation_id": tick_ids[source_tick],
            "primitive_type": "rectangle",
            "bounds": [40, 40, 50, 50],
            "fill": "#00FF00",
        }
        primitives = [
            {**primitive, "observation_id": tick_ids[target_tick]},
        ]
        if ambiguous:
            primitives.append(
                {
                    **primitive,
                    "observation_id": tick_ids[target_tick] + ":other",
                }
            )
        observation = artifacts.import_bytes(
            canonical_bytes(
                {
                    "schema_version": "svm-primitive-observations-0.1",
                    "canvas": [100, 100],
                    "frames": [
                        {"tick": source_tick, "primitives": [primitive]},
                        {"tick": target_tick, "primitives": primitives},
                    ],
                }
            ),
            media_type=OBSERVATION_MEDIA_TYPE,
        )
        store.commit(
            store.head,
            Transaction(
                f"transaction:record-endpoints-{source_tick}-{target_tick}",
                (AppendReferencesChange((observation.document_reference(),)),),
            ),
        )
        proposal = TemporalCorrespondenceAdapter().propose(
            request(store, artifact_ids=(observation.artifact_id,)), artifacts
        )
        ProposalAcceptor().accept(store, proposal, artifacts)
        evidence = proposal.preview_artifacts[0].artifact_id
        candidates = json.loads(artifacts.get(evidence).content)["candidates"]
        supported = [item for item in candidates if item["status"] == "SUPPORTED"]
        correspondence_ids.append(evidence)
        inference_ids.append((supported or candidates)[0]["inference_id"])
    return tuple(correspondence_ids), inference_ids


def promotion_options(inference_ids, *, schedule, missing, limit):
    return {
        "inference_ids": inference_ids,
        "expected_tick_schedule": list(schedule),
        "missing_ticks": list(missing),
        "max_missing_occurrences": limit,
    }


class MultiGapSparseEvidenceTest(unittest.TestCase):
    def assert_unchanged(self, store, before):
        self.assertEqual((store.head, store.get_document(store.head)), before)

    def test_frozen_observations_have_real_absence_only_at_missing_ticks(self):
        state = prepare()
        self.assertEqual(
            [frame.content for frame in state.frames],
            rendered_observations(state.truth),
        )
        for tick, frame in zip(SCHEDULE, state.frames, strict=True):
            visible = {
                element.get("data-svm-entity") for element in ET.fromstring(frame.content).iter()
            }
            if tick in MISSING:
                self.assertNotIn(TARGET, visible)
            else:
                self.assertIn(TARGET, visible)
            self.assertTrue(set(ANCHORS) <= visible)

    def test_two_isolated_gaps_promote_atomically_with_exact_bindings(self):
        state = prepare()
        policy = json.loads(state.artifacts.get(state.policy_id).content)
        self.assertEqual(policy["schema_version"], "svm-multi-gap-observation-policy-0.2")
        self.assertEqual(policy["policy_identity"], MULTI_GAP_POLICY)
        self.assertEqual(policy["expected_tick_schedule"], list(SCHEDULE))
        self.assertEqual(policy["missing_ticks"], list(MISSING))
        self.assertEqual(policy["observed_ticks"], list(OBSERVED))
        self.assertEqual(policy["max_missing_occurrences"], 2)
        self.assertEqual(
            [
                (
                    gap["source_tick"],
                    gap["target_tick"],
                    tuple(gap["missing_ticks"]),
                    gap["merged_occurrences"],
                )
                for gap in policy["gaps"]
            ],
            [(0, 24, (12,), 1), (24, 48, (36,), 1)],
        )
        self.assertEqual(read_multi_gap_policy(state.artifacts.get(state.policy_id)), policy)
        identity = next(
            item
            for item in state.store.get_document(state.store.head)["temporal_identities"]
            if item["id"] == state.identity_id
        )
        self.assertEqual([item["tick"] for item in identity["bindings"]], list(OBSERVED))
        self.assertNotIn(12, [item["tick"] for item in identity["bindings"]])
        self.assertNotIn(36, [item["tick"] for item in identity["bindings"]])
        self.assertEqual(len(identity["provenance"]), 2)
        # The S10D v0.1 reader documents only ValueError; it must reject v0.2.
        with self.assertRaises(ValueError):
            read_sparse_policy(state.artifacts.get(state.policy_id))

    def test_merged_two_occurrence_gap_promotes_with_one_bridge(self):
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        correspondences, inferences = primitive_evidence(store, artifacts, ((0, 36),))
        proposal = MultiGapTemporalIdentityPromotionAdapter().propose(
            request(
                store,
                artifact_ids=correspondences,
                options=promotion_options(
                    inferences,
                    schedule=(0, 12, 24, 36),
                    missing=(12, 24),
                    limit=2,
                ),
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, proposal, artifacts)
        policy = json.loads(artifacts.get(proposal.preview_artifacts[0].artifact_id).content)
        self.assertEqual(len(policy["gaps"]), 1)
        self.assertEqual(policy["gaps"][0]["missing_ticks"], [12, 24])
        self.assertEqual(policy["gaps"][0]["merged_occurrences"], 2)
        self.assertEqual(
            (policy["gaps"][0]["source_tick"], policy["gaps"][0]["target_tick"]),
            (0, 36),
        )
        identity = store.get_document(store.head)["temporal_identities"][0]
        self.assertEqual([item["tick"] for item in identity["bindings"]], [0, 36])

    def test_invalid_schedules_limits_and_missing_sets_reject(self):
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        cases = [
            ((0, 12, 24, 36, 48), (12, 36), 0),
            ((0, 12, 24, 36, 48), (12, 36), True),
            ((0, 12, 24, 36, 48), (12, 36), 1.5),
            ((0, 12, 24, 36, 48), (), 2),
            ((0, 12, 24, 36, 48), (13,), 2),
            ((0, 12, 24, 36, 48), (0,), 2),
            ((0, 12, 24, 36, 48), (48,), 2),
            ((0, 12, 24, 36, 48), (12, 36), 1),
            ((0, 12, 24, 36), (12, 24), 1),
            ((0, 12, 12, 24, 36), (12,), 2),
            ((0, 12, 24, 36, 48), (12, 12), 2),
        ]
        before = (store.head, store.get_document(store.head))
        for schedule, missing, limit in cases:
            with self.subTest(schedule=schedule, missing=missing, limit=limit):
                with self.assertRaises(MultiGapObservationError):
                    MultiGapTemporalIdentityPromotionAdapter().propose(
                        request(
                            store,
                            artifact_ids=(),
                            options=promotion_options(
                                ["inference:one"],
                                schedule=schedule,
                                missing=missing,
                                limit=limit,
                            ),
                        ),
                        artifacts,
                    )
        self.assert_unchanged(store, before)
        self.assertFalse(store.get_document(store.head).get("temporal_identities"))

    def test_uncertain_gap_rejects_the_whole_proposal(self):
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        correspondences, inferences = primitive_evidence(
            store, artifacts, ((0, 24),), ambiguous=True
        )
        before = (store.head, store.get_document(store.head))
        with self.assertRaises(MultiGapObservationError):
            MultiGapTemporalIdentityPromotionAdapter().propose(
                request(
                    store,
                    artifact_ids=correspondences,
                    options=promotion_options(
                        inferences,
                        schedule=(0, 12, 24, 36),
                        missing=(12,),
                        limit=2,
                    ),
                ),
                artifacts,
            )
        self.assert_unchanged(store, before)
        self.assertFalse(store.get_document(store.head).get("temporal_identities"))

    def test_tampered_gap_candidate_inference_and_geometry_reject_atomically(self):
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        correspondences, inferences = primitive_evidence(store, artifacts, ((0, 24), (24, 48)))
        proposal = MultiGapTemporalIdentityPromotionAdapter().propose(
            request(
                store,
                artifact_ids=correspondences,
                options=promotion_options(
                    inferences,
                    schedule=(0, 12, 24, 36, 48),
                    missing=(12, 36),
                    limit=2,
                ),
            ),
            artifacts,
        )
        policy_change = proposal.transaction.changes[-1]
        before = (store.head, store.get_document(store.head))
        promotion = proposal.transaction.changes[0]
        forged_correspondence = replace(promotion.correspondences[0], target_tick=12)
        forged_promotion = replace(promotion, correspondences=(forged_correspondence,))
        wrong = replace(
            proposal,
            transaction=replace(
                proposal.transaction,
                changes=(forged_promotion, *proposal.transaction.changes[1:]),
            ),
        )
        with self.assertRaises(ProposalArtifactError):
            ProposalAcceptor().accept(store, wrong, artifacts)
        self.assert_unchanged(store, before)

        wrong = replace(
            policy_change,
            inference_ids=(policy_change.inference_ids[0], "inference:forged"),
        )
        with self.assertRaises(ProposalArtifactError):
            ProposalAcceptor().accept(
                store,
                replace(
                    proposal,
                    transaction=replace(
                        proposal.transaction,
                        changes=(*proposal.transaction.changes[:-1], wrong),
                    ),
                ),
                artifacts,
            )
        self.assert_unchanged(store, before)

        original = artifacts.get(policy_change.correspondence_references[0]["id"])
        payload = json.loads(original.content)
        payload["candidates"][0]["support_score"] = 0.99
        forged = artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=original.media_type,
            kind=original.kind,
            provenance=original.provenance,
        )
        references = list(policy_change.correspondence_references)
        references[0] = forged.document_reference()
        wrong = replace(policy_change, correspondence_references=tuple(references))
        promotion_changes = [
            replace(
                change,
                references=tuple(
                    forged.document_reference() if item["id"] == original.artifact_id else item
                    for item in change.references
                ),
            )
            for change in proposal.transaction.changes[:-1]
        ]
        wrong_proposal = replace(
            proposal,
            transaction=replace(
                proposal.transaction,
                changes=(*promotion_changes, wrong),
            ),
            required_artifact_ids=tuple(
                forged.artifact_id if item == original.artifact_id else item
                for item in proposal.required_artifact_ids
            ),
        )
        with self.assertRaises(ProposalArtifactError):
            ProposalAcceptor().accept(store, wrong_proposal, artifacts)
        self.assert_unchanged(store, before)

        original = artifacts.get(policy_change.observation_references[0]["id"])
        observation = json.loads(original.content)
        observation["frames"][1]["primitives"][0]["bounds"] = [41, 40, 51, 50]
        forged_observation = artifacts.import_bytes(
            canonical_bytes(observation),
            media_type=original.media_type,
            kind=original.kind,
            provenance=original.provenance,
        )
        references = list(policy_change.observation_references)
        references[0] = forged_observation.document_reference()
        wrong = replace(policy_change, observation_references=tuple(references))
        wrong_proposal = replace(
            proposal,
            transaction=replace(
                proposal.transaction,
                changes=(*proposal.transaction.changes[:-1], wrong),
            ),
            required_artifact_ids=tuple(
                forged_observation.artifact_id if item == original.artifact_id else item
                for item in proposal.required_artifact_ids
            ),
        )
        with self.assertRaises(ProposalArtifactError):
            ProposalAcceptor().accept(store, wrong_proposal, artifacts)
        self.assert_unchanged(store, before)

    def test_subset_s0_s4_evidence_is_rejected(self):
        state = prepare()
        store, artifacts = state.store, state.artifacts
        identity = next(
            item
            for item in store.get_document(store.head)["temporal_identities"]
            if item["id"] == state.identity_id
        )
        bindings = {item["tick"]: item["observation_id"] for item in identity["bindings"]}
        extra_correspondences, extra_inferences = primitive_evidence(
            store,
            artifacts,
            ((0, 48),),
            tick_ids={0: bindings[0], 48: bindings[48]},
        )
        extra = TemporalIdentityPromotionAdapter().propose(
            request(
                store,
                artifact_ids=extra_correspondences,
                options={"inference_ids": extra_inferences},
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, extra, artifacts)
        before = (store.head, store.get_document(store.head))
        with self.assertRaisesRegex(
            MultiGapCompensationError,
            "complete S0/S4 interval set derived from identity provenance",
        ):
            MultiGapCameraCompensatedMotionAdapter().propose(
                request(
                    store,
                    artifact_ids=state.inputs,
                    options=state.options,
                ),
                artifacts,
            )
        self.assert_unchanged(store, before)

    def test_second_or_different_gap_policy_for_one_identity_rejects(self):
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        first, first_inferences = primitive_evidence(store, artifacts, ((0, 36),))
        accepted = MultiGapTemporalIdentityPromotionAdapter().propose(
            request(
                store,
                artifact_ids=first,
                options=promotion_options(
                    first_inferences,
                    schedule=(0, 12, 24, 36),
                    missing=(12, 24),
                    limit=2,
                ),
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, accepted, artifacts)
        second, second_inferences = primitive_evidence(store, artifacts, ((0, 24),))
        before = (store.head, store.get_document(store.head))
        with self.assertRaisesRegex(DocumentError, "second or different gap policy"):
            MultiGapTemporalIdentityPromotionAdapter().propose(
                request(
                    store,
                    artifact_ids=second,
                    options=promotion_options(
                        second_inferences,
                        schedule=(0, 12, 24, 36),
                        missing=(12,),
                        limit=2,
                    ),
                ),
                artifacts,
            )
        self.assert_unchanged(store, before)
        policies = [
            reference
            for reference in store.get_document(store.head)["references"]
            if reference.get("media_type") == MULTI_GAP_POLICY_MEDIA_TYPE
        ]
        self.assertEqual(len(policies), 1)

    def test_v01_sparse_policy_after_v02_multi_gap_policy_rejects(self):
        # spec/61: the duplicate-policy rule is enforced in both cross-version
        # directions, so the frozen v0.1 sparse attach path must also reject
        # an identity that already holds a v0.2 multi-gap policy.
        base, _ = documents()
        store, artifacts = RevisionStore.create(base), ArtifactStore()
        correspondences, inferences = primitive_evidence(store, artifacts, ((0, 24), (24, 48)))
        accepted = MultiGapTemporalIdentityPromotionAdapter().propose(
            request(
                store,
                artifact_ids=correspondences,
                options=promotion_options(
                    inferences,
                    schedule=(0, 12, 24, 36, 48),
                    missing=(12, 36),
                    limit=2,
                ),
            ),
            artifacts,
        )
        ProposalAcceptor().accept(store, accepted, artifacts)
        before = (store.head, store.get_document(store.head))
        with self.assertRaisesRegex(DocumentError, "multiple gap"):
            SparseTemporalIdentityPromotionAdapter().propose(
                request(
                    store,
                    artifact_ids=(correspondences[0],),
                    options={
                        "inference_ids": [inferences[0]],
                        "expected_tick_schedule": [0, 12, 24, 48],
                        "missing_tick": 12,
                    },
                ),
                artifacts,
            )
        self.assert_unchanged(store, before)
        policies = [
            reference
            for reference in store.get_document(store.head)["references"]
            if reference.get("media_type")
            in (MULTI_GAP_POLICY_MEDIA_TYPE, SPARSE_POLICY_MEDIA_TYPE)
        ]
        self.assertEqual(len(policies), 1)
        self.assertEqual(policies[0]["media_type"], MULTI_GAP_POLICY_MEDIA_TYPE)

    def test_cross_version_policy_media_is_not_readable(self):
        artifacts = ArtifactStore()
        secret = artifacts.import_bytes(
            canonical_bytes({"schema_version": "svm-sparse-observation-policy-0.1"}),
            media_type=SPARSE_POLICY_MEDIA_TYPE,
        )
        with self.assertRaises(MultiGapObservationError):
            read_multi_gap_policy(secret)
        legacy = artifacts.import_bytes(
            canonical_bytes({"schema_version": "svm-multi-gap-observation-policy-0.2"}),
            media_type=MULTI_GAP_POLICY_MEDIA_TYPE,
        )
        # The S10D v0.1 reader documents only ValueError; it must reject v0.2.
        with self.assertRaises(ValueError):
            read_sparse_policy(legacy)

    def test_camera_chain_must_cover_the_full_schedule(self):
        with self.assertRaisesRegex(MultiGapCompensationError, "Camera chain"):
            prepare(camera_ticks=SCHEDULE[:-1])

    def test_compensation_uses_exact_endpoint_spans_and_no_missing_interval(self):
        state = prepare()
        store, artifacts = state.store, state.artifacts
        translation = json.loads(
            artifacts.get(state.compensation.preview_artifacts[0].artifact_id).content
        )
        similarity = json.loads(
            artifacts.get(state.compensation.preview_artifacts[1].artifact_id).content
        )
        expected_pairs = [(0, 24), (24, 48)]
        for payload, component in ((translation, "translation"), (similarity, "similarity")):
            self.assertEqual(
                payload["schema_version"],
                f"svm-camera-compensated-{component}-motion-0.3",
            )
            self.assertEqual(
                payload["identity"],
                f"svm-camera-compensated-{component}-motion@0.3",
            )
            self.assertEqual(
                payload["policy_identity"], "svm-multi-gap-camera-similarity-compensation@0.1"
            )
            self.assertEqual(payload["sparse_observation_policy_artifact_id"], state.policy_id)
            self.assertEqual(
                [(item["source_tick"], item["target_tick"]) for item in payload["intervals"]],
                expected_pairs,
            )
            self.assertEqual(
                [(span["source_tick"], span["target_tick"]) for span in payload["camera_spans"]],
                expected_pairs,
            )
            for interval in payload["intervals"]:
                self.assertNotIn(interval["source_tick"], MISSING)
                self.assertNotIn(interval["target_tick"], MISSING)
                self.assertIn("correspondence_inference_id", interval)
                self.assertIn("source_geometry_artifact_id", interval)
        consensus = json.loads(artifacts.get(state.camera_id).content)
        dense = consensus["intervals"]
        spans = translation["camera_spans"]
        self.assertEqual((spans[0]["source_tick"], spans[0]["target_tick"]), (0, 24))
        self.assertEqual(spans[0]["source_view_transform"], dense[0]["source_view_transform"])
        self.assertEqual(spans[0]["target_view_transform"], dense[1]["target_view_transform"])
        self.assertEqual(
            spans[0]["source_camera_interval_ids"],
            [item["interval_id"] for item in dense[:2]],
        )
        self.assertEqual((spans[1]["source_tick"], spans[1]["target_tick"]), (24, 48))
        self.assertEqual(
            spans[1]["source_camera_interval_ids"],
            [item["interval_id"] for item in dense[2:4]],
        )
        repeated = multi_gap_payloads(
            state.compensation.base_revision_id,
            tuple(artifacts.get(item) for item in state.inputs),
        )
        self.assertEqual(canonical_bytes(repeated[0]), canonical_bytes(translation))
        self.assertEqual(canonical_bytes(repeated[1]), canonical_bytes(similarity))
        with self.assertRaisesRegex(CameraCompensationError, "intervals must match"):
            CameraCompensatedMotionAdapter().propose(
                request(
                    store,
                    artifact_ids=state.inputs[:3],
                    options=state.options,
                ),
                artifacts,
            )

    def test_authoring_interpolation_and_no_missing_tick_lineage(self):
        state = prepare()
        store = state.store
        author(state)
        recovered = store.get_document(store.head)
        identity = next(
            item for item in recovered["temporal_identities"] if item["id"] == state.identity_id
        )
        self.assertEqual([item["tick"] for item in identity["bindings"]], list(OBSERVED))
        group_tracks = [
            track
            for track in recovered["animation"]["content"]
            if track.get("target", {}).get("group") == GROUP
        ]
        camera_tracks = [
            track
            for track in recovered["animation"]["content"]
            if track.get("target", {}).get("camera") == "presentation"
        ]
        self.assertEqual(len(group_tracks), 4)
        self.assertEqual(len(camera_tracks), 4)
        for track in group_tracks:
            self.assertEqual([key["tick"] for key in track["keyframes"]], list(OBSERVED))
            self.assertEqual(
                track["provenance"]["evidence_artifact_id"],
                state.compensation.preview_artifacts[1].artifact_id,
            )
        for track in camera_tracks:
            self.assertEqual([key["tick"] for key in track["keyframes"]], list(SCHEDULE))
            self.assertEqual(track["provenance"]["evidence_artifact_id"], state.camera_id)
        actual, truth = MotionEvaluator(recovered), MotionEvaluator(state.truth)
        for tick in MISSING:
            sample = actual.sample_document(tick)["groups"][0]["transform"]
            index = 0 if tick < OBSERVED[1] else 1
            for track in group_tracks:
                property_name = track["target"]["property"]
                values = [key["value"] for key in track["keyframes"]]
                expected = (values[index] + values[index + 1]) / 2
                if property_name.startswith("translate."):
                    actual_value = sample["translate"][0 if property_name.endswith("x") else 1]
                else:
                    actual_value = sample[property_name]
                self.assertAlmostEqual(actual_value, expected)
        maximum = 0.0
        for tick in SCHEDULE:
            left = actual.sample_document(tick)["groups"][0]["transform"]
            right = truth.sample_document(tick)["groups"][0]["transform"]
            if tick in OBSERVED:
                maximum = max(
                    maximum,
                    *(
                        abs(a - b)
                        for a, b in zip(
                            (*left["translate"], left["rotation_degrees"], left["scale"]),
                            (*right["translate"], right["rotation_degrees"], right["scale"]),
                            strict=True,
                        )
                    ),
                )
            left_camera = actual.sample_document(tick)["presentation"]["camera"]
            right_camera = truth.sample_document(tick)["presentation"]["camera"]
            maximum = max(
                maximum,
                *(
                    abs(a - b)
                    for a, b in zip(
                        (
                            *left_camera["position"],
                            left_camera["rotation_degrees"],
                            left_camera["scale"],
                        ),
                        (
                            *right_camera["position"],
                            right_camera["rotation_degrees"],
                            right_camera["scale"],
                        ),
                        strict=True,
                    )
                ),
            )
        self.assertLess(maximum, TOLERANCE)

    def test_full_recovery_is_deterministic(self):
        first, second = prepare(), prepare()
        self.assertEqual(first.policy_id, second.policy_id)
        self.assertEqual(first.identity_id, second.identity_id)
        self.assertEqual(
            tuple(preview.artifact_id for preview in first.compensation.preview_artifacts),
            tuple(preview.artifact_id for preview in second.compensation.preview_artifacts),
        )
        author(first)
        author(second)
        self.assertEqual(
            first.store.get_document(first.store.head),
            second.store.get_document(second.store.head),
        )


if __name__ == "__main__":
    unittest.main()
