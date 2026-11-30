"""Safe YAML parser, validator, and starter generator for Architecture Contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from repodna.contract.models import ArchitectureContract
from repodna.security.validators import SecurityValidationError, is_safe_subpath

MAX_CONTRACT_SIZE_BYTES = 524_288  # 512 KB
MAX_BASELINE_SIZE_BYTES = 5_242_880  # 5 MB
DEFAULT_CONTRACT_FILENAME = "architecture.yml"
DEFAULT_CONTRACT_PATH = Path(".repodna") / DEFAULT_CONTRACT_FILENAME

STARTER_CONTRACT_YAML = """# RepoDNA Architecture Contract Specification
# Schema version: 1
version: 1

policy:
  mode: advisory          # Options: advisory | enforce
  unknown_behavior: warn  # Options: warn | ignore | fail

rules:
  - id: LAYER-001
    title: Domain Layer Isolation
    description: Core domain models must not import presentation, API, or infrastructure modules.
    from:
      - "domain/**"
      - "**/domain/**"
    disallow_imports:
      - "api/**"
      - "frontend/**"
      - "infrastructure/**"
    severity: error
    remediation: Invert the dependency using domain interfaces or repository abstractions.

  - id: BOUNDARY-001
    title: Frontend to Backend Boundary
    description: Client-side UI modules must not directly import server-side backend implementations.
    from:
      - "frontend/**"
    disallow_imports:
      - "backend/**"
    severity: warning
    remediation: Call backend endpoints via REST API or shared client contracts instead of direct import.
"""


def load_contract_from_yaml(content: str) -> ArchitectureContract:
    """Parses and validates an ArchitectureContract from a YAML string safely."""
    if len(content.encode("utf-8")) > MAX_CONTRACT_SIZE_BYTES:
        raise SecurityValidationError(
            "CONTRACT_SIZE_LIMIT_EXCEEDED",
            f"Architecture contract exceeds maximum allowed size of {MAX_CONTRACT_SIZE_BYTES} bytes.",
        )

    try:
        from repodna.security.safe_yaml import safe_load_bounded_yaml

        data: Any = safe_load_bounded_yaml(content, max_bytes=MAX_CONTRACT_SIZE_BYTES, max_aliases=0)
    except SecurityValidationError:
        raise
    except Exception as exc:
        raise ValueError(f"Failed to parse contract YAML: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Contract YAML must define a mapping/dictionary at the top level.")

    return ArchitectureContract.model_validate(data)


def load_contract_file(path: Path | str, *, repo_root: Path | str | None = None) -> ArchitectureContract:
    """Loads an ArchitectureContract from a file with symlink, containment, size, and binary checks."""
    from repodna.security.validators import safe_read_evidence_file

    raw_path = Path(path)
    if raw_path.is_symlink():
        raise SecurityValidationError(
            "CONTRACT_SYMLINK_REJECTED",
            f"Symbolic link contract file is not permitted: '{raw_path}'.",
        )
    if repo_root is not None:
        root_res = Path(repo_root).resolve()
        if not is_safe_subpath(root_res, raw_path):
            raise SecurityValidationError(
                "CONTRACT_PATH_ESCAPE",
                f"Architecture contract '{raw_path}' escapes repository root '{root_res}'.",
            )
        rel = raw_path.resolve().relative_to(root_res).as_posix()
        content, _, file_exists = safe_read_evidence_file(root_res, rel, max_file_bytes=MAX_CONTRACT_SIZE_BYTES)
        if not file_exists:
            raise FileNotFoundError(f"Architecture contract file not found: {raw_path}")
        return load_contract_from_yaml(content)

    file_path = raw_path.resolve()
    if not file_path.exists():
        raise FileNotFoundError(f"Architecture contract file not found: {file_path}")
    if not file_path.is_file():
        raise ValueError(f"Path is not a regular file: {file_path}")

    size = file_path.stat().st_size
    if size > MAX_CONTRACT_SIZE_BYTES:
        raise SecurityValidationError(
            "CONTRACT_SIZE_LIMIT_EXCEEDED",
            f"Architecture contract '{file_path.name}' exceeds limit ({size} > {MAX_CONTRACT_SIZE_BYTES} bytes).",
        )

    raw_bytes = file_path.read_bytes()
    if b"\x00" in raw_bytes[:8192]:
        raise SecurityValidationError(
            "BINARY_FILE_BLOCKED",
            f"Architecture contract '{file_path.name}' appears to be a binary file.",
        )
    return load_contract_from_yaml(raw_bytes.decode("utf-8", errors="replace"))


def find_contract_file(repo_path: Path | str) -> Path | None:
    """Discovers standard architecture contract file in repository root or .repodna/ directory safely."""
    root = Path(repo_path).resolve()
    candidates = [
        root / ".repodna" / "architecture.yml",
        root / ".repodna" / "architecture.yaml",
        root / "architecture.yml",
        root / "architecture.yaml",
    ]
    for c in candidates:
        if c.is_symlink():
            continue
        if not is_safe_subpath(root, c):
            continue
        if c.exists() and c.is_file():
            return c
    return None


def init_starter_contract(repo_path: Path | str, overwrite: bool = False) -> Path:
    """Generates starter .repodna/architecture.yml in target repository."""
    root = Path(repo_path).resolve()
    target_dir = root / ".repodna"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / DEFAULT_CONTRACT_FILENAME

    if target_file.exists() and not overwrite:
        raise FileExistsError(f"Architecture contract already exists at '{target_file}'. Pass overwrite=True to replace.")

    target_file.write_text(STARTER_CONTRACT_YAML, encoding="utf-8")
    return target_file


def load_baseline_file(
    path: Path | str | None,
    repo_root: Path | str | None = None,
) -> set[tuple[str, str, str]]:
    """Loads a set of (rule_id, source_file, target_file) baseline entries from JSON file.

    Fail-safe policy:
    - If path is None or empty: returns empty set (baseline is optional).
    - If path is specified but does not exist: raises FileNotFoundError.
    - If path escapes repository root: raises SecurityValidationError.
    - If path exceeds size limit: raises SecurityValidationError.
    - If JSON is malformed or invalid schema: raises ValueError.
    - If valid and empty: returns empty set.
    - If valid and populated: returns validated set of violations.
    """
    if path is None or (isinstance(path, str) and not path.strip()):
        return set()

    file_path = Path(path).resolve()

    if repo_root is not None:
        safe_root = Path(repo_root).resolve()
        if not is_safe_subpath(safe_root, file_path):
            raise SecurityValidationError(
                "PATH_TRAVERSAL_DETECTED",
                f"Baseline file path '{file_path}' escapes repository root '{safe_root}'.",
            )

    if not file_path.exists():
        raise FileNotFoundError(f"Baseline file explicitly specified but does not exist: {file_path}")

    if not file_path.is_file():
        raise ValueError(f"Baseline path is not a regular file: {file_path}")

    size = file_path.stat().st_size
    if size > MAX_BASELINE_SIZE_BYTES:
        raise SecurityValidationError(
            "BASELINE_SIZE_EXCEEDED",
            f"Baseline file '{file_path.name}' exceeds limit ({size} > {MAX_BASELINE_SIZE_BYTES} bytes).",
        )

    try:
        content = file_path.read_text(encoding="utf-8")
        data = json.loads(content)
    except Exception as exc:
        raise ValueError(f"Corrupted or invalid JSON in baseline file '{file_path}': {exc}") from exc

    if isinstance(data, list):
        items: set[tuple[str, str, str]] = set()
        for idx, entry in enumerate(data):
            if not isinstance(entry, dict):
                raise ValueError(
                    f"Corrupted baseline entry at index {idx} in '{file_path}': expected object/dict, got {type(entry).__name__}."
                )
            rid = entry.get("rule_id")
            src = entry.get("source_file")
            tgt = entry.get("target_file")
            if not (
                isinstance(rid, str)
                and isinstance(src, str)
                and isinstance(tgt, str)
                and rid.strip()
                and src.strip()
                and tgt.strip()
            ):
                raise ValueError(
                    f"Corrupted baseline entry at index {idx} in '{file_path}': "
                    f"must contain non-empty 'rule_id', 'source_file', and 'target_file'. Got: {entry}"
                )
            items.add((rid.strip(), src.strip(), tgt.strip()))
        return items

    if isinstance(data, dict):
        if "baseline_violations" not in data:
            raise ValueError(
                f"Invalid baseline format in '{file_path}': root object must contain 'baseline_violations' array."
            )
        violations = data["baseline_violations"]
        if not isinstance(violations, list):
            raise ValueError(
                f"Invalid baseline format in '{file_path}': 'baseline_violations' must be a list."
            )
        items = set()
        for idx, entry in enumerate(violations):
            if not isinstance(entry, dict):
                raise ValueError(
                    f"Corrupted baseline violation at index {idx} in '{file_path}': expected object/dict."
                )
            rid = entry.get("rule_id")
            src = entry.get("source_file")
            tgt = entry.get("target_file")
            if not (
                isinstance(rid, str)
                and isinstance(src, str)
                and isinstance(tgt, str)
                and rid.strip()
                and src.strip()
                and tgt.strip()
            ):
                raise ValueError(
                    f"Corrupted baseline violation at index {idx} in '{file_path}': "
                    f"must contain non-empty 'rule_id', 'source_file', and 'target_file'. Got: {entry}"
                )
            items.add((rid.strip(), src.strip(), tgt.strip()))
        return items

    raise ValueError(
        f"Invalid baseline schema in '{file_path}': root must be a list of violation objects or a dict with 'baseline_violations'."
    )
