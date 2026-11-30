"""Variance-aware structural API contract compatibility engine (OpenAPI 3.0/3.1).

Producer/consumer variance semantics:
- Requests (contravariant): adding required parameters/properties, restricting enums,
  or narrowing types is BREAKING; adding optional properties is NON_BREAKING.
- Responses (covariant): removing status codes or properties or incompatible type changes
  are BREAKING; expanding response enums is POTENTIALLY_BREAKING for exhaustive clients.
- Structural classification only; never guarantees runtime production failure or safety.
"""

from __future__ import annotations

import hashlib

from repodna.workspace.models import (
    CompatibilityClassification,
    ContractCompatibilityFinding,
    ContractDefinition,
    ContractOperation,
)


def _fid(contract_id: str, endpoint: str, change_type: str, detail: str) -> str:
    raw = f"{contract_id}|{endpoint}|{change_type}|{detail}"
    return f"compat_{hashlib.sha256(raw.encode()).hexdigest()[:12]}"


def _compare_operation(
    *,
    before: ContractOperation,
    after: ContractOperation,
    contract_id: str,
    provider_repo_id: str,
    provider_alias: str,
    consumers: list[str],
) -> list[ContractCompatibilityFinding]:
    findings: list[ContractCompatibilityFinding] = []
    ep = f"{before.method} {before.path}"

    # 1. Operation ID rename (codegen risk)
    if before.operation_id and after.operation_id and before.operation_id != after.operation_id:
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "operation_renamed", f"{before.operation_id}->{after.operation_id}"),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="operation_renamed",
                classification=CompatibilityClassification.POTENTIALLY_BREAKING,
                message=f"operationId renamed from '{before.operation_id}' to '{after.operation_id}'.",
                evidence=f"{ep}: operationId {before.operation_id} -> {after.operation_id}",
                confidence=0.8,
                suggested_verification="Verify generated SDK/client method names in consumer repositories.",
            )
        )

    # 2. New required request parameters (contravariant -> BREAKING)
    before_req_p = set(before.required_params)
    for new_p in sorted(set(after.required_params) - before_req_p):
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "new_required_param", new_p),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="new_required_parameter",
                classification=CompatibilityClassification.BREAKING,
                message=f"New required request parameter '{new_p}' added to {ep}.",
                evidence=f"{ep}: required parameter +{new_p}",
                confidence=0.95,
                suggested_verification=f"Ensure all consumers supply required parameter '{new_p}'.",
            )
        )

    # 3. New required request body properties (contravariant -> BREAKING)
    before_req_body = set(before.request_required_props)
    for new_prop in sorted(set(after.request_required_props) - before_req_body):
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "new_required_request_property", new_prop),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="new_required_request_property",
                classification=CompatibilityClassification.BREAKING,
                message=f"New required request body property '{new_prop}' added to {ep}.",
                evidence=f"{ep}: requestBody.required +{new_prop}",
                confidence=0.95,
                suggested_verification=f"Update consumer request payloads for {ep} to include '{new_prop}'.",
            )
        )

    # Optional request property addition -> NON_BREAKING (explicitly recorded when non-required)
    for opt_prop in sorted(set(after.request_props) - set(before.request_props) - set(after.request_required_props)):
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "optional_request_property_added", opt_prop),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="optional_request_property_added",
                classification=CompatibilityClassification.NON_BREAKING,
                message=f"Optional request property '{opt_prop}' added to {ep}.",
                evidence=f"{ep}: requestBody.properties +{opt_prop} (optional)",
                confidence=0.95,
            )
        )

    # 4. Request property type incompatibility & enum restriction
    for prop, btype in before.request_props.items():
        if prop in after.request_props and after.request_props[prop] != btype:
            findings.append(
                ContractCompatibilityFinding(
                    finding_id=_fid(contract_id, ep, "request_type_changed", f"{prop}:{btype}->{after.request_props[prop]}"),
                    provider_repository_id=provider_repo_id,
                    provider_alias=provider_alias,
                    affected_consumer_repositories=consumers,
                    contract_id=contract_id,
                    endpoint=ep,
                    change_type="request_type_incompatibility",
                    classification=CompatibilityClassification.BREAKING,
                    message=f"Request property '{prop}' type changed from '{btype}' to '{after.request_props[prop]}'.",
                    evidence=f"{ep}: request.{prop} {btype} -> {after.request_props[prop]}",
                    confidence=0.92,
                )
            )

    for prop, benum in before.request_enums.items():
        if prop in after.request_enums:
            removed_vals = sorted(set(benum) - set(after.request_enums[prop]))
            if removed_vals:
                findings.append(
                    ContractCompatibilityFinding(
                        finding_id=_fid(contract_id, ep, "request_enum_restricted", f"{prop}:{','.join(removed_vals)}"),
                        provider_repository_id=provider_repo_id,
                        provider_alias=provider_alias,
                        affected_consumer_repositories=consumers,
                        contract_id=contract_id,
                        endpoint=ep,
                        change_type="request_enum_restriction",
                        classification=CompatibilityClassification.BREAKING,
                        message=f"Request enum '{prop}' removed allowed value(s): {removed_vals}.",
                        evidence=f"{ep}: request.{prop}.enum -{removed_vals}",
                        confidence=0.95,
                    )
                )

    # 5. Authentication / security tightening
    if set(after.security_schemes) - set(before.security_schemes):
        added_sec = sorted(set(after.security_schemes) - set(before.security_schemes))
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "security_added", ",".join(added_sec)),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="authentication_requirement_change",
                classification=CompatibilityClassification.BREAKING,
                message=f"New security requirement(s) {added_sec} added to {ep}.",
                evidence=f"{ep}: security +{added_sec}",
                confidence=0.9,
            )
        )

    # 6. Response status removal, property removal, type change, enum expansion (covariant)
    for rem_status in sorted(set(before.response_statuses) - set(after.response_statuses)):
        findings.append(
            ContractCompatibilityFinding(
                finding_id=_fid(contract_id, ep, "response_status_removed", rem_status),
                provider_repository_id=provider_repo_id,
                provider_alias=provider_alias,
                affected_consumer_repositories=consumers,
                contract_id=contract_id,
                endpoint=ep,
                change_type="removed_response_status",
                classification=CompatibilityClassification.BREAKING,
                message=f"Response status '{rem_status}' removed from {ep}.",
                evidence=f"{ep}: responses -{rem_status}",
                confidence=0.95,
            )
        )

    for status_code, bprops in before.response_props.items():
        aprops = after.response_props.get(status_code)
        if aprops is None:
            continue
        for rem_prop in sorted(set(bprops) - set(aprops)):
            findings.append(
                ContractCompatibilityFinding(
                    finding_id=_fid(contract_id, ep, "response_property_removed", f"{status_code}:{rem_prop}"),
                    provider_repository_id=provider_repo_id,
                    provider_alias=provider_alias,
                    affected_consumer_repositories=consumers,
                    contract_id=contract_id,
                    endpoint=ep,
                    change_type="response_property_removal",
                    classification=CompatibilityClassification.BREAKING,
                    message=f"Response ({status_code}) property '{rem_prop}' removed from {ep}.",
                    evidence=f"{ep}: response[{status_code}] -{rem_prop}",
                    confidence=0.95,
                )
            )
        for prop, btype in bprops.items():
            if prop in aprops and aprops[prop] != btype:
                findings.append(
                    ContractCompatibilityFinding(
                        finding_id=_fid(contract_id, ep, "response_type_changed", f"{status_code}:{prop}"),
                        provider_repository_id=provider_repo_id,
                        provider_alias=provider_alias,
                        affected_consumer_repositories=consumers,
                        contract_id=contract_id,
                        endpoint=ep,
                        change_type="response_type_incompatibility",
                        classification=CompatibilityClassification.BREAKING,
                        message=f"Response ({status_code}) property '{prop}' type changed from '{btype}' to '{aprops[prop]}'.",
                        evidence=f"{ep}: response[{status_code}].{prop} {btype} -> {aprops[prop]}",
                        confidence=0.92,
                    )
                )

    for status_code, benums in before.response_enums.items():
        aenums = after.response_enums.get(status_code, {})
        for prop, bvals in benums.items():
            if prop in aenums:
                added_vals = sorted(set(aenums[prop]) - set(bvals))
                if added_vals:
                    findings.append(
                        ContractCompatibilityFinding(
                            finding_id=_fid(contract_id, ep, "response_enum_expanded", f"{status_code}:{prop}"),
                            provider_repository_id=provider_repo_id,
                            provider_alias=provider_alias,
                            affected_consumer_repositories=consumers,
                            contract_id=contract_id,
                            endpoint=ep,
                            change_type="response_enum_expansion",
                            classification=CompatibilityClassification.POTENTIALLY_BREAKING,
                            message=f"Response ({status_code}) enum '{prop}' expanded with {added_vals} (risk for exhaustive switch clients).",
                            evidence=f"{ep}: response[{status_code}].{prop}.enum +{added_vals}",
                            confidence=0.85,
                            suggested_verification="Verify consumer switch/match statements handle unknown enum variants gracefully.",
                        )
                    )

    return findings


def compare_contracts(
    before: ContractDefinition,
    after: ContractDefinition,
    *,
    affected_consumers: list[str] | None = None,
) -> list[ContractCompatibilityFinding]:
    """Compares before/after ContractDefinitions and returns structural compatibility findings."""
    consumers = sorted(set(affected_consumers or []))
    if before.support_status != "SUPPORTED" or after.support_status != "SUPPORTED":
        return [
            ContractCompatibilityFinding(
                finding_id=_fid(after.contract_id, "*", "unsupported_format", after.format),
                provider_repository_id=after.repository_id,
                provider_alias=after.repository_alias,
                affected_consumer_repositories=consumers,
                contract_id=after.contract_id,
                endpoint="*",
                change_type="unsupported_contract_format",
                classification=CompatibilityClassification.UNKNOWN,
                message=f"Contract format '{after.format}' ({after.support_status}) does not support structural compatibility diffing.",
                evidence=after.file_path,
                confidence=0.0,
            )
        ]

    before_ops = {(op.method.upper(), op.path): op for op in before.operations}
    after_ops = {(op.method.upper(), op.path): op for op in after.operations}
    findings: list[ContractCompatibilityFinding] = []

    for key, bop in sorted(before_ops.items()):
        if key not in after_ops:
            ep = f"{key[0]} {key[1]}"
            findings.append(
                ContractCompatibilityFinding(
                    finding_id=_fid(after.contract_id, ep, "endpoint_removed", ep),
                    provider_repository_id=after.repository_id,
                    provider_alias=after.repository_alias,
                    affected_consumer_repositories=consumers,
                    contract_id=after.contract_id,
                    endpoint=ep,
                    change_type="endpoint_removed",
                    classification=CompatibilityClassification.BREAKING,
                    message=f"Endpoint {ep} was removed from contract '{after.title}'.",
                    evidence=f"{after.file_path}: -{ep}",
                    confidence=0.98,
                    suggested_verification=f"Confirm no consumer still invokes {ep}.",
                )
            )
        else:
            findings.extend(
                _compare_operation(
                    before=bop,
                    after=after_ops[key],
                    contract_id=after.contract_id,
                    provider_repo_id=after.repository_id,
                    provider_alias=after.repository_alias,
                    consumers=consumers,
                )
            )

    return findings
