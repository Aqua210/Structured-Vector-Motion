from __future__ import annotations

import copy
from typing import Any

from ..artifacts import ArtifactKind, ArtifactRepository, ArtifactSnapshot
from ..evaluator import canonical_bytes
from ..proposals import AdapterRequest, Proposal
from ..revisions import AttachMultiGapCompensatedMotionChange
from .camera_compensation import (
    CompensatedMotionPreview,
    _accepted_reference,
    _compensated_payloads,
    _compose,
    _id,
    _inverse,
    _json,
    _one_standard_similarity,
    _one_standard_translation,
    _proposal,
    _static_anchor,
)
from .camera_consensus import MEDIA_TYPE as CAMERA_CONSENSUS_MEDIA_TYPE
from .camera_consensus import canonical_anchor_ids, one_camera_evidence
from .multi_gap_observation import MEDIA_TYPE as MULTI_GAP_MEDIA_TYPE
from .multi_gap_observation import read_multi_gap_policy
from .temporal_correspondence import EVIDENCE_MEDIA_TYPE

POLICY = "svm-multi-gap-camera-similarity-compensation@0.1"
TRANSLATION_MEDIA_TYPE = (
    "application/vnd.svm.camera-compensated-translation-motion+json;version=0.3"
)
SIMILARITY_MEDIA_TYPE = "application/vnd.svm.camera-compensated-similarity-motion+json;version=0.3"
ADAPTER_ID = "adapter:multi-gap-camera-compensated-motion"
ADAPTER_VERSION = "0.1"


class MultiGapCompensationError(ValueError):
    pass


def multi_gap_camera_spans(
    camera: dict,
    camera_id: str,
    policy: dict,
    translation: dict,
    similarity: dict,
) -> list[dict]:
    from .sparse_camera_compensation import camera_view_state_by_tick

    states = camera_view_state_by_tick(camera)
    if list(states) != policy["expected_tick_schedule"]:
        raise MultiGapCompensationError(
            "Complete Camera chain must match the explicit multi-gap schedule"
        )
    ticks = policy["observed_ticks"]
    pairs = list(zip(ticks[:-1], ticks[1:], strict=True))
    gap_by_pair = {(gap["source_tick"], gap["target_tick"]): gap for gap in policy["gaps"]}
    for evidence, label in ((translation, "translation"), (similarity, "similarity")):
        if (
            evidence["temporal_identity_id"] != policy["temporal_identity_id"]
            or [(i["source_tick"], i["target_tick"]) for i in evidence["intervals"]] != pairs
        ):
            raise MultiGapCompensationError(
                "Target evidence must share the exact observed multi-gap interval chain"
            )
        for interval in evidence["intervals"]:
            gap = gap_by_pair.get((interval["source_tick"], interval["target_tick"]))
            if gap is None:
                continue
            if (
                interval.get("correspondence_inference_id") != gap["inference_id"]
                or interval.get("correspondence_evidence_artifact_id")
                != gap["source_correspondence_artifact_id"]
            ):
                raise MultiGapCompensationError(
                    "Multi-gap evidence must retain the policy's exact R0/inference lineage"
                )
            if (
                label == "similarity"
                and interval.get("source_geometry_artifact_id")
                != gap["source_observation_artifact_id"]
            ):
                raise MultiGapCompensationError(
                    "Multi-gap evidence must retain the policy's exact geometry lineage"
                )
    spans = []
    for source, target in pairs:
        content = {
            "source_tick": source,
            "target_tick": target,
            "source_view_transform": states[source],
            "target_view_transform": states[target],
            "relative_view_transform": list(_compose(states[target], _inverse(states[source]))),
            "source_camera_evidence_artifact_id": camera_id,
            "source_camera_interval_ids": [
                interval["interval_id"]
                for interval in camera["intervals"]
                if source <= interval["source_tick"] and interval["target_tick"] <= target
            ],
            "policy_identity": POLICY,
        }
        spans.append({"interval_id": _id("camera-endpoint-span", content), **content})
    return spans


def multi_gap_payloads(revision: str, sources: tuple[ArtifactSnapshot, ...]) -> tuple[dict, dict]:
    if len(sources) != 4 or len({snapshot.artifact_id for snapshot in sources}) != 4:
        raise MultiGapCompensationError(
            "Multi-gap compensation requires Camera, target S0/S4, and the gap policy"
        )
    policies = [snapshot for snapshot in sources if snapshot.media_type == MULTI_GAP_MEDIA_TYPE]
    if len(policies) != 1:
        raise MultiGapCompensationError("Exactly one accepted multi-gap policy is required")
    policy = read_multi_gap_policy(policies[0])
    camera = one_camera_evidence(sources)
    if "anchor_entity_ids" not in camera:
        raise MultiGapCompensationError(
            "Multi-gap recovery requires complete multi-anchor Camera consensus"
        )
    camera_snapshot = next(
        snapshot for snapshot in sources if snapshot.media_type == CAMERA_CONSENSUS_MEDIA_TYPE
    )
    translation, similarity = _one_standard_translation(sources), _one_standard_similarity(sources)
    spans = multi_gap_camera_spans(
        camera, camera_snapshot.artifact_id, policy, translation, similarity
    )
    outputs = _compensated_payloads(
        revision,
        policy["temporal_identity_id"],
        {"intervals": spans},
        translation,
        similarity,
        tuple(snapshot.artifact_id for snapshot in sources),
    )
    gap_by_pair = {(gap["source_tick"], gap["target_tick"]): gap for gap in policy["gaps"]}
    for component, payload in zip(("translation", "similarity"), outputs, strict=True):
        payload.update(
            schema_version=f"svm-camera-compensated-{component}-motion-0.3",
            identity=f"svm-camera-compensated-{component}-motion@0.3",
            policy_identity=POLICY,
            sparse_observation_policy_artifact_id=policies[0].artifact_id,
            camera_spans=spans,
        )
        for interval in payload["intervals"]:
            interval["camera_compensation_policy_identity"] = POLICY
            gap = gap_by_pair.get((interval["source_tick"], interval["target_tick"]))
            if gap is not None:
                interval["correspondence_inference_id"] = gap["inference_id"]
                interval["correspondence_evidence_artifact_id"] = gap[
                    "source_correspondence_artifact_id"
                ]
                interval["source_geometry_artifact_id"] = gap["source_observation_artifact_id"]
            content = {key: value for key, value in interval.items() if key != "interval_id"}
            interval["interval_id"] = _id(f"camera-compensated-{component}-interval", content)
    return outputs


def provenance(component: str, sources: tuple[ArtifactSnapshot, ...]) -> dict:
    return {
        "adapter_id": ADAPTER_ID,
        "adapter_version": ADAPTER_VERSION,
        "policy_identity": POLICY,
        "source_artifact_ids": sorted(snapshot.artifact_id for snapshot in sources),
        "component": component,
    }


class MultiGapCameraCompensatedMotionAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def propose(self, request: AdapterRequest, artifacts: ArtifactRepository) -> Proposal:
        if request.scope not in {(), ("document",)} or set(request.options) != {
            "anchor_entity_ids",
            "target_temporal_identity_id",
        }:
            raise MultiGapCompensationError(
                "Multi-gap compensation requires explicit anchors and target identity"
            )
        anchors = tuple(
            _static_anchor(request.document, item)
            for item in canonical_anchor_ids(request.options["anchor_entity_ids"])
        )
        references = tuple(
            _accepted_reference(request.document, item) for item in sorted(request.artifact_ids)
        )
        sources = tuple(artifacts.resolve_reference(reference) for reference in references)
        payloads = multi_gap_payloads(request.base_revision_id, sources)
        camera = one_camera_evidence(sources)
        if camera["anchor_entity_ids"] != [anchor["id"] for anchor in anchors]:
            raise MultiGapCompensationError("Multi-gap compensation anchors must match consensus")
        identity_id = request.options["target_temporal_identity_id"]
        identities = [
            item
            for item in request.document.get("temporal_identities", [])
            if item["id"] == identity_id
        ]
        if len(identities) != 1 or identity_id != payloads[0]["temporal_identity_id"]:
            raise MultiGapCompensationError(
                "Multi-gap target identity must match policy and evidence"
            )
        provenance_ids = tuple(
            sorted({item["evidence_artifact_id"] for item in identities[0]["provenance"]})
        )
        provenance_references = tuple(
            _accepted_reference(request.document, item) for item in provenance_ids
        )
        provenance_snapshots = {
            item.artifact_id: item
            for item in (artifacts.resolve_reference(ref) for ref in provenance_references)
        }
        validate_identity(identities[0], sources, provenance_snapshots)
        outputs = tuple(
            artifacts.import_bytes(
                canonical_bytes(payload),
                media_type=media,
                kind=ArtifactKind.DERIVED,
                provenance=provenance(component, sources),
            )
            for payload, media, component in zip(
                payloads,
                (TRANSLATION_MEDIA_TYPE, SIMILARITY_MEDIA_TYPE),
                ("translation", "similarity"),
                strict=True,
            )
        )
        change = AttachMultiGapCompensatedMotionChange(
            tuple(output.document_reference() for output in outputs),
            references,
            anchors,
            copy.deepcopy(request.document.get("groups", [])),
            copy.deepcopy(request.document["animation"]),
            copy.deepcopy(request.document.get("presentation", {})),
            request.base_revision_id,
            copy.deepcopy(identities[0]),
            provenance_references=provenance_references,
        )
        return _proposal(
            request,
            self,
            "multi-gap-camera-compensation",
            outputs,
            change,
            CompensatedMotionPreview(
                temporal_identity_id=identity_id,
                interval_count=len(payloads[0]["intervals"]),
            ),
            {
                "anchor_entity_ids": [anchor["id"] for anchor in anchors],
                "target_temporal_identity_id": identity_id,
                "policy_identity": POLICY,
            },
        )


def _promoted_interval_pairs(
    identity: dict, provenance_snapshots: dict[str, ArtifactSnapshot]
) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    for record in identity["provenance"]:
        snapshot = provenance_snapshots.get(record.get("evidence_artifact_id"))
        if (
            snapshot is None
            or snapshot.kind != ArtifactKind.DERIVED
            or snapshot.media_type != EVIDENCE_MEDIA_TYPE
        ):
            raise MultiGapCompensationError(
                "Promoted interval evidence must be accepted R0 evidence"
            )
        try:
            payload = _json(snapshot)
        except ValueError as exc:
            raise MultiGapCompensationError(
                "Promoted interval evidence must be accepted R0 evidence"
            ) from exc
        candidates = [
            item
            for item in payload.get("candidates", [])
            if item.get("candidate_id") == record.get("candidate_id")
            and item.get("inference_id") == record.get("inference_id")
        ]
        if len(candidates) != 1:
            raise MultiGapCompensationError("R1 provenance does not match an exact R0 candidate")
        pair = (candidates[0].get("source_tick"), candidates[0].get("target_tick"))
        if type(pair[0]) is not int or type(pair[1]) is not int:
            raise MultiGapCompensationError("Promoted observed interval ticks are invalid")
        pairs.add(pair)
    if not pairs:
        raise MultiGapCompensationError(
            "Compensation requires at least one promoted observed interval"
        )
    return pairs


def validate_identity(
    identity: dict,
    sources: tuple[ArtifactSnapshot, ...],
    provenance_snapshots: dict[str, ArtifactSnapshot],
) -> None:
    policy = read_multi_gap_policy(
        next(snapshot for snapshot in sources if snapshot.media_type == MULTI_GAP_MEDIA_TYPE)
    )
    if (
        identity["id"] != policy["temporal_identity_id"]
        or [binding["tick"] for binding in identity["bindings"]] != policy["observed_ticks"]
    ):
        raise MultiGapCompensationError(
            "Multi-gap identity must have exactly the planned observed bindings"
        )
    promoted_pairs = _promoted_interval_pairs(identity, provenance_snapshots)
    policy_pairs = set(
        zip(policy["observed_ticks"][:-1], policy["observed_ticks"][1:], strict=True)
    )
    if promoted_pairs != policy_pairs:
        raise MultiGapCompensationError(
            "Compensation requires the complete S0/S4 interval set derived from "
            "identity provenance; subset evidence is rejected"
        )
    bindings = {binding["tick"]: binding["observation_id"] for binding in identity["bindings"]}
    for gap in policy["gaps"]:
        if (
            bindings[gap["source_tick"]] != gap["source_observation_id"]
            or bindings[gap["target_tick"]] != gap["target_observation_id"]
        ):
            raise MultiGapCompensationError("Multi-gap identity gap endpoints do not match policy")
    gap_by_pair = {(gap["source_tick"], gap["target_tick"]): gap for gap in policy["gaps"]}
    provenance = identity["provenance"]
    for evidence in (
        _one_standard_translation(sources),
        _one_standard_similarity(sources),
    ):
        for interval in evidence["intervals"]:
            if not any(
                record.get("inference_id") == interval["correspondence_inference_id"]
                and record.get("evidence_artifact_id")
                == interval["correspondence_evidence_artifact_id"]
                for record in provenance
            ):
                raise MultiGapCompensationError(
                    "Multi-gap evidence lacks exact Temporal Identity promotion provenance"
                )
            gap = gap_by_pair.get((interval["source_tick"], interval["target_tick"]))
            if gap is not None and (
                interval.get("correspondence_inference_id") != gap["inference_id"]
                or interval.get("correspondence_evidence_artifact_id")
                != gap["source_correspondence_artifact_id"]
            ):
                raise MultiGapCompensationError(
                    "Multi-gap evidence does not retain the policy's gap lineage"
                )
            for endpoint in ("source", "target"):
                tick = interval[endpoint + "_tick"]
                if interval.get(endpoint + "_observation_id") != bindings[tick]:
                    raise MultiGapCompensationError(
                        "Multi-gap evidence observation does not belong to target identity"
                    )


def verify_multi_gap_compensation_change(
    change: Any, resolved: dict[str, ArtifactSnapshot]
) -> None:
    sources = tuple(resolved[reference["id"]] for reference in change.source_references)
    payloads = multi_gap_payloads(change.source_revision_id, sources)
    if one_camera_evidence(sources)["anchor_entity_ids"] != [
        anchor["id"] for anchor in change.anchor_entities
    ]:
        raise MultiGapCompensationError("Multi-gap compensation requires every consensus anchor")
    identity = change.temporal_identity
    provenance_ids = tuple(
        sorted({item["evidence_artifact_id"] for item in identity["provenance"]})
    )
    captured_provenance_ids = tuple(
        sorted(reference["id"] for reference in change.provenance_references)
    )
    if captured_provenance_ids != provenance_ids or len(change.provenance_references) != len(
        provenance_ids
    ):
        raise MultiGapCompensationError(
            "Multi-gap compensation must capture the complete R1 provenance"
        )
    validate_identity(
        identity,
        sources,
        {item: resolved[item] for item in provenance_ids},
    )
    if len(change.evidence_references) != 2:
        raise MultiGapCompensationError("Multi-gap compensation requires exactly two outputs")
    for reference, payload, component, media in zip(
        change.evidence_references,
        payloads,
        ("translation", "similarity"),
        (TRANSLATION_MEDIA_TYPE, SIMILARITY_MEDIA_TYPE),
        strict=True,
    ):
        snapshot = resolved[reference["id"]]
        if (
            snapshot.kind != ArtifactKind.DERIVED
            or snapshot.media_type != media
            or snapshot.content != canonical_bytes(payload)
            or snapshot.provenance != provenance(component, sources)
        ):
            raise MultiGapCompensationError(
                "Multi-gap compensated evidence does not match verified endpoints"
            )


def is_multi_gap_similarity(snapshot: ArtifactSnapshot, payload: dict) -> bool:
    return (
        snapshot.media_type == SIMILARITY_MEDIA_TYPE
        and snapshot.provenance.get("adapter_id") == ADAPTER_ID
        and snapshot.provenance.get("policy_identity") == POLICY
        and payload.get("schema_version") == "svm-camera-compensated-similarity-motion-0.3"
        and payload.get("identity") == "svm-camera-compensated-similarity-motion@0.3"
        and payload.get("policy_identity") == POLICY
    )
