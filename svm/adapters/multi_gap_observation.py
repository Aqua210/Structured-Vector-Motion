from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, replace
from typing import Any

from ..artifacts import ArtifactKind, ArtifactRepository, ArtifactSnapshot
from ..evaluator import canonical_bytes
from ..proposals import (
    AdapterRequest,
    GeneratorProvenance,
    PreviewArtifact,
    Proposal,
    ProposalPreview,
)
from ..revisions import (
    AttachMultiGapObservationPolicyChange,
    PromoteTemporalIdentityChange,
    Transaction,
)
from .camera_compensation import _accepted_reference, _json
from .temporal_correspondence import (
    EVIDENCE_MEDIA_TYPE,
    INFERENCE_IDENTITY,
    _infer,
    read_primitive_observations,
)
from .temporal_correspondence import (
    POLICY_IDENTITY as CORRESPONDENCE_POLICY_IDENTITY,
)
from .temporal_identity_promotion import TemporalIdentityPromotionAdapter

POLICY = "svm-multi-gap-observation@0.2"
SCHEMA = "svm-multi-gap-observation-policy-0.2"
MEDIA_TYPE = "application/vnd.svm.sparse-observation-policy+json;version=0.2"
ADAPTER_ID = "adapter:multi-gap-temporal-identity-promotion"
ADAPTER_VERSION = "0.2"


class MultiGapObservationError(ValueError):
    pass


@dataclass(frozen=True)
class MultiGapObservationPreview(ProposalPreview):
    temporal_identity_id: str = ""
    missing_ticks: tuple[int, ...] = ()
    observed_ticks: tuple[int, ...] = ()


def multi_gap_schedule(
    schedule: Any, missing_ticks: Any, max_missing_occurrences: Any
) -> dict[str, Any]:
    """Validate the explicit configured-N multi-gap schedule."""
    if (
        not isinstance(schedule, list)
        or len(schedule) < 3
        or any(type(tick) is not int or tick < 0 for tick in schedule)
        or schedule != sorted(set(schedule))
    ):
        raise MultiGapObservationError(
            "Multi-gap recovery requires an explicit strictly increasing schedule"
        )
    if type(max_missing_occurrences) is not int or max_missing_occurrences < 1:
        raise MultiGapObservationError(
            "max_missing_occurrences must be an explicit positive integer"
        )
    if (
        not isinstance(missing_ticks, list)
        or not missing_ticks
        or any(type(tick) is not int for tick in missing_ticks)
        or missing_ticks != sorted(set(missing_ticks))
    ):
        raise MultiGapObservationError(
            "missing_ticks must be a non-empty sorted list of distinct integers"
        )
    internal = schedule[1:-1]
    if any(tick not in internal for tick in missing_ticks):
        raise MultiGapObservationError("Missing occurrences must be internal schedule members")
    if len(missing_ticks) > max_missing_occurrences:
        raise MultiGapObservationError("Missing occurrence count exceeds max_missing_occurrences")
    missing = set(missing_ticks)
    observed = [tick for tick in schedule if tick not in missing]
    if len(observed) < 2:
        raise MultiGapObservationError(
            "Multi-gap recovery requires at least two observed occurrences"
        )
    gaps: list[dict[str, Any]] = []
    index = 0
    while index < len(schedule):
        if schedule[index] not in missing:
            index += 1
            continue
        start = index
        while index + 1 < len(schedule) and schedule[index + 1] in missing:
            index += 1
        run = schedule[start : index + 1]
        if len(run) > max_missing_occurrences:
            raise MultiGapObservationError("A merged missing run exceeds max_missing_occurrences")
        gaps.append(
            {
                "missing_ticks": list(run),
                "merged_occurrences": len(run),
                "source_tick": schedule[start - 1],
                "target_tick": schedule[index + 1],
            }
        )
        index += 1
    return {
        "expected_tick_schedule": list(schedule),
        "missing_ticks": list(missing_ticks),
        "observed_ticks": observed,
        "max_missing_occurrences": max_missing_occurrences,
        "gaps": gaps,
    }


class MultiGapTemporalIdentityPromotionAdapter:
    """Guard explicit configured-N gaps; delegate identity creation to R1."""

    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def propose(self, request: AdapterRequest, artifacts: ArtifactRepository) -> Proposal:
        if request.scope not in {(), ("document",)}:
            raise MultiGapObservationError("Multi-gap promotion scope must be document")
        required_options = {
            "inference_ids",
            "expected_tick_schedule",
            "missing_ticks",
            "max_missing_occurrences",
        }
        if set(request.options) != required_options:
            raise MultiGapObservationError(
                "Multi-gap promotion requires explicit inference, schedule, missing ticks and limit"
            )
        layout = multi_gap_schedule(
            request.options["expected_tick_schedule"],
            request.options["missing_ticks"],
            request.options["max_missing_occurrences"],
        )
        inference_ids = request.options["inference_ids"]
        if (
            not isinstance(inference_ids, list)
            or not inference_ids
            or any(not isinstance(item, str) for item in inference_ids)
            or len(inference_ids) != len(set(inference_ids))
            or len(inference_ids) != len(layout["gaps"])
        ):
            raise MultiGapObservationError(
                "inference_ids must contain one explicit distinct ID per declared gap"
            )
        if len(request.artifact_ids) != len(layout["gaps"]) or len(
            set(request.artifact_ids)
        ) != len(request.artifact_ids):
            raise MultiGapObservationError(
                "Multi-gap promotion requires one accepted R0 Artifact per gap"
            )
        references = tuple(
            _accepted_reference(request.document, item) for item in request.artifact_ids
        )
        snapshots = [artifacts.resolve_reference(reference) for reference in references]
        ordered = _order_gap_inputs(layout["gaps"], inference_ids, snapshots)
        document = request.document
        promotion_changes: list[PromoteTemporalIdentityChange] = []
        promoted = []
        for _, snapshot, inference_id in ordered:
            ordinary = TemporalIdentityPromotionAdapter().propose(
                replace(
                    request,
                    document=document,
                    artifact_ids=(snapshot.artifact_id,),
                    options={"inference_ids": [inference_id]},
                ),
                artifacts,
            )
            change = ordinary.transaction.changes[0]
            if not isinstance(change, PromoteTemporalIdentityChange):
                raise MultiGapObservationError(
                    "Multi-gap promotion requires the registered R1 Change"
                )
            promotion_changes.append(change)
            promoted.extend(change.correspondences)
            document = ordinary.transaction.apply(document)
        identity_ids = {item.stable_identity_id for item in promoted}
        if len(identity_ids) != 1:
            raise MultiGapObservationError(
                "All declared gaps must promote into one Temporal Identity"
            )
        identity_id = next(iter(identity_ids))
        identity = next(
            item for item in document["temporal_identities"] if item["id"] == identity_id
        )
        correspondences = tuple(item[1] for item in ordered)
        observations = tuple(
            artifacts.resolve_reference(
                _accepted_reference(request.document, _json(item[1])["source_artifact_id"])
            )
            for item in ordered
        )
        payload = multi_gap_policy_payload(
            layout["expected_tick_schedule"],
            layout["missing_ticks"],
            layout["max_missing_occurrences"],
            identity_id,
            inference_ids,
            correspondences,
            observations,
        )
        evidence = artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=MEDIA_TYPE,
            kind=ArtifactKind.DERIVED,
            provenance=policy_provenance(payload),
        )
        observation_references = tuple(
            _accepted_reference(request.document, item.artifact_id) for item in observations
        )
        change = AttachMultiGapObservationPolicyChange(
            evidence.document_reference(),
            references,
            observation_references,
            copy.deepcopy(layout["expected_tick_schedule"]),
            copy.deepcopy(layout["missing_ticks"]),
            layout["max_missing_occurrences"],
            tuple(inference_ids),
            copy.deepcopy(identity),
            request.base_revision_id,
        )
        change.apply(document)
        digest = hashlib.sha256(
            canonical_bytes({"base": request.base_revision_id, "policy": evidence.artifact_id})
        ).hexdigest()[:16]
        generator = GeneratorProvenance(
            self.adapter_id,
            self.adapter_version,
            "svm-multi-gap-observation",
            POLICY,
            copy.deepcopy(request.options),
        )
        return Proposal(
            proposal_id=f"proposal:multi-gap-observation:{digest}",
            base_revision_id=request.base_revision_id,
            generator=generator,
            transaction=Transaction(
                transaction_id=f"transaction:multi-gap-observation:{digest}",
                changes=(*promotion_changes, change),
                message="Promote explicit multi-gap correspondences",
            ),
            preview_artifacts=(
                PreviewArtifact(evidence.artifact_id, evidence.content_hash, MEDIA_TYPE),
            ),
            preview=MultiGapObservationPreview(
                temporal_identity_id=identity_id,
                missing_ticks=tuple(layout["missing_ticks"]),
                observed_ticks=tuple(layout["observed_ticks"]),
            ),
            required_artifact_ids=tuple(
                dict.fromkeys(
                    (
                        evidence.artifact_id,
                        *(item.artifact_id for item in correspondences),
                        *(item.artifact_id for item in observations),
                    )
                )
            ),
            notes=(
                "Explicit configured-N gaps; no observation, binding or keyframe is created "
                "at any missing tick"
            ),
        )


def _order_gap_inputs(
    gaps: list[dict[str, Any]], inference_ids: list[str], snapshots: list[ArtifactSnapshot]
) -> list[tuple[dict[str, Any], ArtifactSnapshot, str]]:
    ordered = []
    for gap, inference_id in zip(gaps, inference_ids, strict=True):
        matches = [
            snapshot
            for snapshot in snapshots
            if any(
                candidate.get("inference_id") == inference_id
                for candidate in _read_r0(snapshot)["candidates"]
            )
        ]
        if len(matches) != 1:
            raise MultiGapObservationError(
                "Each gap inference must belong to exactly one accepted R0 Artifact"
            )
        snapshot = matches[0]
        r0 = _read_r0(snapshot)
        candidates = [
            candidate
            for candidate in r0["candidates"]
            if candidate.get("inference_id") == inference_id
        ]
        if len(candidates) != 1:
            raise MultiGapObservationError("Gap inference is ambiguous")
        candidate = candidates[0]
        if candidate.get("status") != "SUPPORTED":
            raise MultiGapObservationError("Only a SUPPORTED gap correspondence may be promoted")
        if (
            candidate.get("source_tick"),
            candidate.get("target_tick"),
        ) != (gap["source_tick"], gap["target_tick"]):
            raise MultiGapObservationError(
                "Gap correspondence must bridge exactly the declared gap endpoints"
            )
        ordered.append((gap, snapshot, inference_id))
    return ordered


def _read_r0(snapshot: ArtifactSnapshot) -> dict[str, Any]:
    payload = _json(snapshot)
    if (
        snapshot.kind != ArtifactKind.DERIVED
        or snapshot.media_type != EVIDENCE_MEDIA_TYPE
        or payload.get("identity") != INFERENCE_IDENTITY
        or payload.get("policy_identity") != CORRESPONDENCE_POLICY_IDENTITY
        or not isinstance(payload.get("source_artifact_id"), str)
        or not isinstance(payload.get("candidates"), list)
    ):
        raise MultiGapObservationError(
            "Multi-gap promotion requires accepted canonical R0 evidence"
        )
    return payload


def multi_gap_policy_payload(
    schedule: list[int],
    missing_ticks: list[int],
    max_missing_occurrences: int,
    identity_id: str,
    inference_ids: list[str],
    correspondences: tuple[ArtifactSnapshot, ...],
    observations: tuple[ArtifactSnapshot, ...],
) -> dict[str, Any]:
    layout = multi_gap_schedule(schedule, missing_ticks, max_missing_occurrences)
    if (
        len(correspondences) != len(layout["gaps"])
        or len(observations) != len(layout["gaps"])
        or len(inference_ids) != len(layout["gaps"])
        or len(set(inference_ids)) != len(inference_ids)
    ):
        raise MultiGapObservationError(
            "Multi-gap policy requires one correspondence, observation and inference per gap"
        )
    records = []
    for gap, inference_id, correspondence, observation in zip(
        layout["gaps"], inference_ids, correspondences, observations, strict=True
    ):
        r0 = _read_r0(correspondence)
        observed = read_primitive_observations(observation.content)
        if r0["source_artifact_id"] != observation.artifact_id or r0["candidates"] != _infer(
            observed, observation.artifact_id
        ):
            raise MultiGapObservationError(
                "Multi-gap correspondence does not reproduce the formal R0 inference"
            )
        candidates = [
            candidate
            for candidate in r0["candidates"]
            if candidate.get("inference_id") == inference_id
        ]
        if len(candidates) != 1 or candidates[0].get("status") != "SUPPORTED":
            raise MultiGapObservationError("Only a SUPPORTED gap correspondence may be promoted")
        candidate = candidates[0]
        if (
            candidate.get("source_tick"),
            candidate.get("target_tick"),
        ) != (gap["source_tick"], gap["target_tick"]):
            raise MultiGapObservationError(
                "Gap correspondence must bridge exactly the declared gap endpoints"
            )
        records.append(
            {
                "missing_ticks": list(gap["missing_ticks"]),
                "merged_occurrences": gap["merged_occurrences"],
                "source_tick": gap["source_tick"],
                "target_tick": gap["target_tick"],
                "source_observation_id": candidate["source_observation_id"],
                "target_observation_id": candidate["target_observation_id"],
                "candidate_id": candidate["candidate_id"],
                "inference_id": inference_id,
                "source_correspondence_artifact_id": correspondence.artifact_id,
                "source_observation_artifact_id": observation.artifact_id,
            }
        )
    return {
        "schema_version": SCHEMA,
        "policy_identity": POLICY,
        "expected_tick_schedule": list(schedule),
        "missing_ticks": list(missing_ticks),
        "observed_ticks": list(layout["observed_ticks"]),
        "max_missing_occurrences": max_missing_occurrences,
        "temporal_identity_id": identity_id,
        "gaps": records,
        "source_correspondence_artifact_ids": [
            record["source_correspondence_artifact_id"] for record in records
        ],
        "source_observation_artifact_ids": [
            record["source_observation_artifact_id"] for record in records
        ],
    }


def policy_provenance(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "adapter_id": ADAPTER_ID,
        "adapter_version": ADAPTER_VERSION,
        "policy_identity": POLICY,
        "temporal_identity_id": payload["temporal_identity_id"],
        "expected_tick_schedule": payload["expected_tick_schedule"],
        "missing_ticks": payload["missing_ticks"],
        "max_missing_occurrences": payload["max_missing_occurrences"],
        "source_correspondence_artifact_ids": payload["source_correspondence_artifact_ids"],
        "source_observation_artifact_ids": payload["source_observation_artifact_ids"],
    }


def read_multi_gap_policy(snapshot: ArtifactSnapshot) -> dict[str, Any]:
    payload = _json(snapshot)
    if (
        snapshot.kind != ArtifactKind.DERIVED
        or snapshot.media_type != MEDIA_TYPE
        or payload.get("schema_version") != SCHEMA
        or payload.get("policy_identity") != POLICY
        or type(payload.get("max_missing_occurrences")) is not int
        or canonical_bytes(payload) != snapshot.content
        or snapshot.provenance != policy_provenance(payload)
    ):
        raise MultiGapObservationError("Invalid accepted multi-gap observation policy")
    layout = multi_gap_schedule(
        payload.get("expected_tick_schedule"),
        payload.get("missing_ticks"),
        payload.get("max_missing_occurrences"),
    )
    if payload.get("observed_ticks") != layout["observed_ticks"]:
        raise MultiGapObservationError(
            "Multi-gap policy observed ticks do not match its explicit schedule"
        )
    records = payload.get("gaps")
    if not isinstance(records, list) or len(records) != len(layout["gaps"]):
        raise MultiGapObservationError("Multi-gap policy requires one record per declared gap")
    for record, gap in zip(records, layout["gaps"], strict=True):
        if (
            not isinstance(record, dict)
            or record.get("missing_ticks") != gap["missing_ticks"]
            or record.get("merged_occurrences") != gap["merged_occurrences"]
            or record.get("source_tick") != gap["source_tick"]
            or record.get("target_tick") != gap["target_tick"]
            or not isinstance(record.get("inference_id"), str)
            or not isinstance(record.get("candidate_id"), str)
            or not isinstance(record.get("source_observation_id"), str)
            or not isinstance(record.get("target_observation_id"), str)
            or not isinstance(record.get("source_correspondence_artifact_id"), str)
            or not isinstance(record.get("source_observation_artifact_id"), str)
        ):
            raise MultiGapObservationError(
                "Multi-gap policy gap record does not match the explicit schedule"
            )
    inference_ids = [record["inference_id"] for record in records]
    if len(set(inference_ids)) != len(inference_ids):
        raise MultiGapObservationError("Multi-gap policy inference IDs must be unique")
    if payload.get("source_correspondence_artifact_ids") != [
        record["source_correspondence_artifact_id"] for record in records
    ] or payload.get("source_observation_artifact_ids") != [
        record["source_observation_artifact_id"] for record in records
    ]:
        raise MultiGapObservationError("Multi-gap policy source lineage must match its gap records")
    return payload


def verify_multi_gap_policy_change(change: Any, resolved: dict[str, ArtifactSnapshot]) -> None:
    snapshot = resolved[change.evidence_reference["id"]]
    correspondences = tuple(
        resolved[reference["id"]] for reference in change.correspondence_references
    )
    observations = tuple(resolved[reference["id"]] for reference in change.observation_references)
    expected = multi_gap_policy_payload(
        change.expected_tick_schedule,
        change.missing_ticks,
        change.max_missing_occurrences,
        change.temporal_identity["id"],
        list(change.inference_ids),
        correspondences,
        observations,
    )
    read_multi_gap_policy(snapshot)
    if snapshot.content != canonical_bytes(expected):
        raise MultiGapObservationError("Multi-gap policy does not match its explicit gap contract")
    identity = change.temporal_identity
    if [binding["tick"] for binding in identity["bindings"]] != expected["observed_ticks"]:
        raise MultiGapObservationError(
            "Multi-gap identity bindings must be exactly the planned observed ticks"
        )
    bindings = {binding["tick"]: binding["observation_id"] for binding in identity["bindings"]}
    provenance = {
        (record.get("inference_id"), record.get("evidence_artifact_id"))
        for record in identity["provenance"]
    }
    for gap in expected["gaps"]:
        if (
            bindings[gap["source_tick"]] != gap["source_observation_id"]
            or bindings[gap["target_tick"]] != gap["target_observation_id"]
            or (gap["inference_id"], gap["source_correspondence_artifact_id"]) not in provenance
        ):
            raise MultiGapObservationError(
                "Multi-gap identity must retain exact observed endpoints and R1 provenance"
            )
