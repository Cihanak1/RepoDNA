"""Typed and versioned domain models for RepoDNA v0.13.0 Multi-Repository Intelligence."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

WORKSPACE_SCHEMA_VERSION = "1.0"
MAX_WORKSPACE_REPOS = 32
MAX_MANIFEST_BYTES = 262_144
MAX_YAML_DEPTH = 16
MAX_CONCURRENT_REPOS = 4
MAX_IMPACT_HOPS = 6
MAX_IMPACT_NODES = 250
MAX_OPENAPI_BYTES = 2_097_152
MAX_OPENAPI_REF_DEPTH = 12


class WorkspaceValidationError(ValueError):
    """Structured fail-closed validation error for workspace manifests and operations."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RepositoryMembershipStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    MISSING = "MISSING"
    INACCESSIBLE = "INACCESSIBLE"
    UNSUPPORTED = "UNSUPPORTED"
    ANALYZING = "ANALYZING"
    FAILED = "FAILED"
    STALE = "STALE"


class WorkspaceConsistencyStatus(StrEnum):
    VERIFIED_VECTOR = "VERIFIED_VECTOR"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    CHANGES_PENDING = "CHANGES_PENDING"
    STALE = "STALE"
    INCOMPLETE = "INCOMPLETE"
    UNKNOWN = "UNKNOWN"


class CrossRepoEdgeKind(StrEnum):
    PACKAGE_DEPENDENCY = "PACKAGE_DEPENDENCY"
    PROJECT_REFERENCE = "PROJECT_REFERENCE"
    SOURCE_IMPORT = "SOURCE_IMPORT"
    SDK_CONSUMER = "SDK_CONSUMER"
    HTTP_API_CONSUMER = "HTTP_API_CONSUMER"
    GRPC_CONSUMER = "GRPC_CONSUMER"
    MESSAGE_CHANNEL = "MESSAGE_CHANNEL"
    SHARED_CONTRACT = "SHARED_CONTRACT"
    CONFIGURED_RELATIONSHIP = "CONFIGURED_RELATIONSHIP"
    CANDIDATE_RELATIONSHIP = "CANDIDATE_RELATIONSHIP"


class ResolutionStatus(StrEnum):
    VERIFIED = "VERIFIED"
    CANDIDATE = "CANDIDATE"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"
    EXTERNAL = "EXTERNAL"
    UNSUPPORTED = "UNSUPPORTED"


class CompatibilityClassification(StrEnum):
    BREAKING = "BREAKING"
    POTENTIALLY_BREAKING = "POTENTIALLY_BREAKING"
    NON_BREAKING = "NON_BREAKING"
    UNKNOWN = "UNKNOWN"


class VersionCompatibilityStatus(StrEnum):
    DECLARED_COMPATIBLE = "DECLARED_COMPATIBLE"
    DECLARED_INCOMPATIBLE = "DECLARED_INCOMPATIBLE"
    VERSION_UNKNOWN = "VERSION_UNKNOWN"
    CONSTRAINT_UNSUPPORTED = "CONSTRAINT_UNSUPPORTED"
    AMBIGUOUS_PROVIDER = "AMBIGUOUS_PROVIDER"


class ImpactLevel(StrEnum):
    DIRECT_VERIFIED = "DIRECT_VERIFIED"
    TRANSITIVE_VERIFIED = "TRANSITIVE_VERIFIED"
    DIRECT_CANDIDATE = "DIRECT_CANDIDATE"
    TRANSITIVE_CANDIDATE = "TRANSITIVE_CANDIDATE"
    UNKNOWN = "UNKNOWN"


class WorkspacePolicyVerdict(StrEnum):
    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


class WorkspacePolicyKind(StrEnum):
    FORBIDDEN_REPO_DEPENDENCY = "forbidden_repo_dependency"
    ALLOWED_DEPENDENCY_DIRECTION = "allowed_dependency_direction"
    NO_CIRCULAR_REPO_DEPENDENCIES = "no_circular_repo_dependencies"
    REQUIRED_CONTRACT_BOUNDARY = "required_contract_boundary"
    API_COMPATIBILITY_ENFORCEMENT = "api_compatibility_enforcement"
    MAX_CROSS_REPO_COUPLING = "max_cross_repo_coupling"


class WorkspaceRepositoryEntry(BaseModel):
    """Explicitly declared repository member in repodna-workspace.yml."""

    alias: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    path: str = Field(..., min_length=1, max_length=1024)
    role: str = Field(default="service", max_length=64)
    profile: str = Field(default="standard", max_length=32)
    contracts: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class WorkspacePolicyRule(BaseModel):
    """Declarative zero-execution workspace architecture policy rule."""

    rule_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    kind: WorkspacePolicyKind
    severity: str = Field(default="warning", pattern=r"^(critical|warning|info)$")
    title: str = Field(..., min_length=2, max_length=200)
    enforce_on_candidates: bool = False
    params: dict[str, Any] = Field(default_factory=dict)


class WorkspaceResourceLimits(BaseModel):
    """Bounded global execution limits for multi-repository analysis."""

    max_concurrent_repos: int = Field(default=2, ge=1, le=MAX_CONCURRENT_REPOS)
    max_workers_per_repo: int = Field(default=2, ge=1, le=4)
    max_impact_hops: int = Field(default=4, ge=1, le=MAX_IMPACT_HOPS)
    max_impact_nodes: int = Field(default=200, ge=10, le=MAX_IMPACT_NODES)


class WorkspaceManifest(BaseModel):
    """Versioned, declarative multi-repository workspace manifest (`repodna-workspace.yml`)."""

    schema_version: str = WORKSPACE_SCHEMA_VERSION
    workspace_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=500)
    repositories: list[WorkspaceRepositoryEntry] = Field(default_factory=list)
    service_mappings: dict[str, str] = Field(default_factory=dict)
    package_mappings: dict[str, str] = Field(default_factory=dict)
    policies: list[WorkspacePolicyRule] = Field(default_factory=list)
    limits: WorkspaceResourceLimits = Field(default_factory=WorkspaceResourceLimits)
    manifest_dir: str = ""
    manifest_fingerprint: str = ""


class RepositorySnapshotRef(BaseModel):
    """Per-repository identity and snapshot provenance inside a WorkspaceSnapshot vector."""

    repository_id: str
    alias: str
    display_name: str
    canonical_path: str
    status: RepositoryMembershipStatus
    snapshot_id: str | None = None
    commit_sha: str | None = None
    is_dirty: bool = False
    is_worktree: bool = False
    remote_url: str | None = None
    languages: list[str] = Field(default_factory=list)
    total_files: int = 0
    health_score: float | None = None
    health_grade: str | None = None
    error_message: str | None = None
    reused_from_cache: bool = False
    duration_ms: float = 0.0


class WorkspaceSnapshot(BaseModel):
    """Composite snapshot vector across workspace repositories (explicitly non-atomic)."""

    workspace_id: str
    workspace_snapshot_id: str
    manifest_fingerprint: str
    policy_fingerprint: str
    consistency_status: WorkspaceConsistencyStatus
    consistency_note: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    repositories: list[RepositorySnapshotRef] = Field(default_factory=list)
    available_count: int = 0
    missing_or_failed_count: int = 0


class PackageIdentity(BaseModel):
    """Static package identity extracted from repository metadata (distinct from repository_id)."""

    package_key: str
    ecosystem: str  # python, npm, cargo, go, nuget, maven, cmake
    name: str
    version: str | None = None
    repository_id: str
    repository_alias: str
    manifest_file: str
    evidence: str


class PackageDependencyDecl(BaseModel):
    """Declared dependency of a repository on a package or local project."""

    source_repository_id: str
    source_alias: str
    ecosystem: str
    target_name: str
    version_constraint: str | None = None
    is_local_path_ref: bool = False
    local_target_path: str | None = None
    manifest_file: str
    from_lockfile: bool = False
    evidence: str


class VersionConstraintFinding(BaseModel):
    """Evaluation of a consumer's declared version constraint against a workspace provider."""

    source_repository_id: str
    source_alias: str
    target_repository_id: str | None = None
    target_alias: str | None = None
    ecosystem: str
    package_name: str
    declared_constraint: str | None = None
    provider_version: str | None = None
    status: VersionCompatibilityStatus
    reason: str
    evidence: str


class EndpointIdentity(BaseModel):
    """Static HTTP/gRPC/channel endpoint discovered from AST or contract files."""

    endpoint_id: str
    protocol: str = "http"
    method: str = "GET"
    path: str
    operation_id: str | None = None
    repository_id: str
    repository_alias: str
    source_file: str
    line: int | None = None
    source_kind: str = "ast_route"  # ast_route | openapi | compose | k8s
    confidence: float = 0.7


class ServiceIdentity(BaseModel):
    """Static service catalog entry (explicitly NOT runtime network observability)."""

    service_id: str
    repository_id: str
    repository_alias: str
    name: str
    language: str
    framework: str
    entry_points: list[str] = Field(default_factory=list)
    provided_endpoints: list[EndpointIdentity] = Field(default_factory=list)
    consumed_endpoints: list[str] = Field(default_factory=list)
    contract_ids: list[str] = Field(default_factory=list)
    config_references: list[str] = Field(default_factory=list)
    confidence: float = 0.7
    limitations: list[str] = Field(default_factory=list)


class ContractOperation(BaseModel):
    """Normalized OpenAPI operation representation for deterministic structural diffing."""

    path: str
    method: str
    operation_id: str | None = None
    required_params: list[str] = Field(default_factory=list)
    optional_params: list[str] = Field(default_factory=list)
    request_required_props: list[str] = Field(default_factory=list)
    request_props: dict[str, str] = Field(default_factory=dict)
    request_enums: dict[str, list[str]] = Field(default_factory=dict)
    response_statuses: list[str] = Field(default_factory=list)
    response_props: dict[str, dict[str, str]] = Field(default_factory=dict)
    response_enums: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    security_schemes: list[str] = Field(default_factory=list)


class ContractDefinition(BaseModel):
    """Parsed static API contract document (OpenAPI 3.0/3.1, or PARTIAL/UNSUPPORTED notice)."""

    contract_id: str
    format: str  # openapi_3_0 | openapi_3_1 | protobuf | asyncapi | graphql
    support_status: str = "SUPPORTED"  # SUPPORTED | PARTIAL | UNSUPPORTED
    title: str
    version: str | None = None
    repository_id: str
    repository_alias: str
    file_path: str
    fingerprint: str
    operations: list[ContractOperation] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ContractCompatibilityFinding(BaseModel):
    """Variance-aware structural compatibility finding between before/after API contracts."""

    finding_id: str
    provider_repository_id: str
    provider_alias: str
    affected_consumer_repositories: list[str] = Field(default_factory=list)
    contract_id: str
    endpoint: str
    change_type: str
    classification: CompatibilityClassification
    message: str
    evidence: str
    confidence: float = 0.9
    limitation: str = (
        "Structural contract analysis only; does not guarantee runtime production failure or compatibility."
    )
    suggested_verification: str = ""


class CrossRepositoryEdge(BaseModel):
    """Evidence-backed directed relationship between two repositories."""

    edge_id: str
    source_repository_id: str
    source_alias: str
    target_repository_id: str | None = None
    target_alias: str | None = None
    source_symbol_or_file: str = ""
    target_symbol_or_file: str = ""
    kind: CrossRepoEdgeKind
    resolution_status: ResolutionStatus
    confidence: float
    evidence: list[str] = Field(default_factory=list)
    snapshot_vector_id: str = ""
    note: str = ""


class WorkspaceCycle(BaseModel):
    """Cross-repository circular dependency cycle."""

    cycle_id: str
    repository_aliases: list[str]
    repository_ids: list[str]
    verified_only: bool
    edge_ids: list[str]


class WorkspaceTopologyGraph(BaseModel):
    """Hierarchical workspace dependency graph."""

    workspace_id: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[CrossRepositoryEdge] = Field(default_factory=list)
    verified_cycles: list[WorkspaceCycle] = Field(default_factory=list)
    candidate_cycles: list[WorkspaceCycle] = Field(default_factory=list)
    coverage_note: str = (
        "Static cross-repository topology only. Absence of detected cycles does not prove runtime acyclicity."
    )


class WorkspaceImpactItem(BaseModel):
    """Affected downstream repository/symbol/test for a cross-repository change."""

    repository_id: str
    repository_alias: str
    impact_level: ImpactLevel
    hop_distance: int
    via_edge_ids: list[str] = Field(default_factory=list)
    candidate_symbols: list[str] = Field(default_factory=list)
    related_tests: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class WorkspaceImpactReport(BaseModel):
    """Bounded cross-repository change impact report."""

    workspace_id: str
    changed_repository_id: str
    changed_alias: str
    changed_targets: list[str] = Field(default_factory=list)
    direct_impacts: list[WorkspaceImpactItem] = Field(default_factory=list)
    transitive_impacts: list[WorkspaceImpactItem] = Field(default_factory=list)
    compatibility_findings: list[ContractCompatibilityFinding] = Field(default_factory=list)
    truncated: bool = False
    limitations: list[str] = Field(default_factory=list)


class WorkspacePolicyFinding(BaseModel):
    """Single workspace-level policy evaluation result."""

    rule_id: str
    kind: WorkspacePolicyKind
    severity: str
    verdict: WorkspacePolicyVerdict
    message: str
    source_alias: str | None = None
    target_alias: str | None = None
    evidence: list[str] = Field(default_factory=list)


class WorkspacePolicyReport(BaseModel):
    """Workspace Architecture Guardian report."""

    workspace_id: str
    verdict: WorkspacePolicyVerdict
    findings: list[WorkspacePolicyFinding] = Field(default_factory=list)
    evaluated_rules: int = 0
    incomplete_reason: str | None = None


class WorkspaceContextBlock(BaseModel):
    """Repository-attributed block inside a global-budgeted WorkspaceContextPack."""

    block_id: str
    repository_id: str
    repository_alias: str
    category: str
    title: str
    content: str
    estimated_tokens: int
    evidence: list[str] = Field(default_factory=list)


class WorkspaceContextPack(BaseModel):
    """Token-budgeted multi-repository AI agent context pack."""

    workspace_id: str
    workspace_snapshot_id: str
    task: str
    token_budget: int
    used_tokens: int
    tokenizer_mode: str = "estimated"
    blocks: list[WorkspaceContextBlock] = Field(default_factory=list)
    omitted_count: int = 0
    limitations: list[str] = Field(default_factory=list)


class WorkspaceAnalysisResult(BaseModel):
    """Unified multi-repository analysis output."""

    schema_version: str = WORKSPACE_SCHEMA_VERSION
    workspace_id: str
    workspace_name: str
    snapshot: WorkspaceSnapshot
    packages: list[PackageIdentity] = Field(default_factory=list)
    package_dependencies: list[PackageDependencyDecl] = Field(default_factory=list)
    version_findings: list[VersionConstraintFinding] = Field(default_factory=list)
    services: list[ServiceIdentity] = Field(default_factory=list)
    contracts: list[ContractDefinition] = Field(default_factory=list)
    topology: WorkspaceTopologyGraph
    policy_report: WorkspacePolicyReport
    duration_ms: float = 0.0
    reused_repositories: int = 0
    recomputed_repositories: int = 0
    limitations: list[str] = Field(default_factory=list)
