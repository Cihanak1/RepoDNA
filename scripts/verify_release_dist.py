"""Verify existing GitHub Release Python distributions before PyPI publication.

Downloads the already-published wheel, sdist, and SHA256SUMS.txt from a GitHub
Release without rebuilding anything, verifies tag/commit identity, SHA-256
integrity against both SHA256SUMS.txt and GitHub Release asset digests, bundled
WebUI production assets, twine strict metadata checks, and clean Python 3.12
virtual environment installation + CLI + Workstation startup + 47 MCP tools.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

TAG_PATTERN = re.compile(r"^v([0-9]+\.[0-9]+\.[0-9]+)$")
DIST_SUFFIXES = (".whl", ".tar.gz", ".tgz", ".zip", ".egg")
EXPECTED_DIST_NAME = "repodna-engine"
EXPECTED_MCP_TOOL_COUNT = 47


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        text=True,
        capture_output=capture,
        check=False,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )
    return result


def _parse_checksums(checksums_path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in checksums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            raise RuntimeError(f"Malformed checksum line in SHA256SUMS.txt: {line!r}")
        digest = parts[0].lower()
        filename = parts[-1].lstrip("*")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RuntimeError(f"Invalid SHA-256 hex digest in SHA256SUMS.txt: {digest!r}")
        if filename in parsed:
            raise RuntimeError(f"Duplicate filename entry in SHA256SUMS.txt: {filename}")
        parsed[filename] = digest
    return parsed


def _parse_metadata_headers(metadata_text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in metadata_text.splitlines():
        if not line.strip():
            break
        if ":" in line:
            key, value = line.split(":", 1)
            headers.setdefault(key.strip(), value.strip())
    return headers


def _inspect_wheel(wheel_path: Path, expected_version: str) -> dict[str, Any]:
    meta_entry = f"repodna_engine-{expected_version}.dist-info/METADATA"
    with zipfile.ZipFile(wheel_path, "r") as zf:
        names = set(zf.namelist())
        if meta_entry not in names:
            raise RuntimeError(f"Wheel missing metadata file: {meta_entry}")
        headers = _parse_metadata_headers(zf.read(meta_entry).decode("utf-8"))
        if headers.get("Name") != EXPECTED_DIST_NAME:
            raise RuntimeError(
                f"Wheel metadata Name mismatch: expected {EXPECTED_DIST_NAME!r}, "
                f"got {headers.get('Name')!r}"
            )
        if headers.get("Version") != expected_version:
            raise RuntimeError(
                f"Wheel metadata Version mismatch: expected {expected_version!r}, "
                f"got {headers.get('Version')!r}"
            )

        index_entry = "repodna/webui/index.html"
        if index_entry not in names:
            raise RuntimeError(f"Wheel missing bundled WebUI entry: {index_entry}")
        index_html = zf.read(index_entry).decode("utf-8")
        if '<div id="root">' not in index_html or "/assets/" not in index_html:
            raise RuntimeError("Wheel repodna/webui/index.html does not reference production assets")

        js_assets = sorted(
            n for n in names if n.startswith("repodna/webui/assets/") and n.endswith(".js")
        )
        css_assets = sorted(
            n for n in names if n.startswith("repodna/webui/assets/") and n.endswith(".css")
        )
        if not js_assets or not css_assets:
            raise RuntimeError(
                f"Wheel missing compiled WebUI bundles (js={len(js_assets)}, css={len(css_assets)})"
            )
        return {
            "metadata_name": headers["Name"],
            "metadata_version": headers["Version"],
            "index_html": index_entry,
            "js_assets": js_assets,
            "css_assets": css_assets,
        }


def _inspect_sdist(sdist_path: Path, expected_version: str) -> dict[str, Any]:
    root_prefix = f"repodna_engine-{expected_version}"
    pkg_info_entry = f"{root_prefix}/PKG-INFO"
    index_entry = f"{root_prefix}/backend/repodna/webui/index.html"
    assets_prefix = f"{root_prefix}/backend/repodna/webui/assets/"

    with tarfile.open(sdist_path, "r:gz") as tf:
        names = set(tf.getnames())
        if pkg_info_entry not in names:
            raise RuntimeError(f"SDist missing PKG-INFO: {pkg_info_entry}")
        pkg_file = tf.extractfile(pkg_info_entry)
        if pkg_file is None:
            raise RuntimeError(f"Unable to read {pkg_info_entry} from sdist")
        headers = _parse_metadata_headers(pkg_file.read().decode("utf-8"))
        if headers.get("Name") != EXPECTED_DIST_NAME:
            raise RuntimeError(
                f"SDist PKG-INFO Name mismatch: expected {EXPECTED_DIST_NAME!r}, "
                f"got {headers.get('Name')!r}"
            )
        if headers.get("Version") != expected_version:
            raise RuntimeError(
                f"SDist PKG-INFO Version mismatch: expected {expected_version!r}, "
                f"got {headers.get('Version')!r}"
            )

        if index_entry not in names:
            raise RuntimeError(f"SDist missing bundled WebUI entry: {index_entry}")
        idx_file = tf.extractfile(index_entry)
        if idx_file is None:
            raise RuntimeError(f"Unable to read {index_entry} from sdist")
        index_html = idx_file.read().decode("utf-8")
        if '<div id="root">' not in index_html or "/assets/" not in index_html:
            raise RuntimeError("SDist repodna/webui/index.html does not reference production assets")

        js_assets = sorted(
            n for n in names if n.startswith(assets_prefix) and n.endswith(".js")
        )
        css_assets = sorted(
            n for n in names if n.startswith(assets_prefix) and n.endswith(".css")
        )
        if not js_assets or not css_assets:
            raise RuntimeError(
                f"SDist missing compiled WebUI bundles (js={len(js_assets)}, css={len(css_assets)})"
            )
        return {
            "metadata_name": headers["Name"],
            "metadata_version": headers["Version"],
            "index_html": index_entry,
            "js_assets": js_assets,
            "css_assets": css_assets,
        }


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_get(url: str, timeout: float = 5.0) -> tuple[int, str]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return int(exc.code), body


def _verify_clean_install(
    dist_path: Path,
    expected_version: str,
    label: str,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"repodna-clean-{label}-") as tmp:
        tmp_path = Path(tmp)
        venv_dir = tmp_path / "venv"
        work_dir = tmp_path / "workspace"
        work_dir.mkdir(parents=True, exist_ok=True)

        _run([sys.executable, "-m", "venv", str(venv_dir)])

        bin_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        py_exe = bin_dir / ("python.exe" if os.name == "nt" else "python")
        repodna_exe = bin_dir / ("repodna.exe" if os.name == "nt" else "repodna")

        _run([str(py_exe), "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
        _run([str(py_exe), "-m", "pip", "install", "--quiet", "--no-cache-dir", str(dist_path)])

        version_res = _run([str(repodna_exe), "--version"], cwd=work_dir)
        version_out = version_res.stdout.strip()
        if version_out != f"repodna {expected_version}":
            raise RuntimeError(
                f"[{label}] repodna --version mismatch: expected 'repodna {expected_version}', "
                f"got {version_out!r}"
            )

        doctor_res = _run([str(repodna_exe), "doctor"], cwd=work_dir)
        if "Core Engine Status: HEALTHY" not in doctor_res.stdout:
            raise RuntimeError(
                f"[{label}] repodna doctor did not report HEALTHY:\n{doctor_res.stdout}"
            )

        mcp_res = _run(
            [
                str(py_exe),
                "-c",
                (
                    "import json; "
                    "from repodna.mcp.server import RepoDNAMCPServer; "
                    "srv = RepoDNAMCPServer(tool_profile='full'); "
                    "tools = srv.get_tools_list(); "
                    "print(json.dumps({'count': len(tools), 'sample': [t['name'] for t in tools[:5]]}))"
                ),
            ],
            cwd=work_dir,
        )
        mcp_lines = [line.strip() for line in mcp_res.stdout.splitlines() if line.strip().startswith("{")]
        if not mcp_lines:
            raise RuntimeError(f"[{label}] Failed to parse MCP tool count output: {mcp_res.stdout}")
        mcp_payload = json.loads(mcp_lines[-1])
        mcp_count = int(mcp_payload["count"])
        if mcp_count != EXPECTED_MCP_TOOL_COUNT:
            raise RuntimeError(
                f"[{label}] Expected {EXPECTED_MCP_TOOL_COUNT} MCP tools, found {mcp_count}"
            )

        port = _find_free_port()
        proc = subprocess.Popen(
            [
                str(repodna_exe),
                "start",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=str(work_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            base_url = f"http://127.0.0.1:{port}"
            health_data: dict[str, Any] | None = None
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=5)
                    raise RuntimeError(
                        f"[{label}] repodna start exited early ({proc.returncode})\n"
                        f"STDOUT:\n{out}\nSTDERR:\n{err}"
                    )
                try:
                    status, body = _http_get(f"{base_url}/api/health", timeout=2.0)
                    if status == 200:
                        health_data = json.loads(body)
                        break
                except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                    time.sleep(0.3)

            if health_data is None:
                raise RuntimeError(f"[{label}] Timed out waiting for /api/health on port {port}")
            if health_data.get("version") != expected_version:
                raise RuntimeError(
                    f"[{label}] /api/health version mismatch: expected {expected_version!r}, "
                    f"got {health_data.get('version')!r}"
                )

            root_status, root_html = _http_get(f"{base_url}/")
            if root_status != 200 or '<div id="root">' not in root_html or "/assets/" not in root_html:
                raise RuntimeError(
                    f"[{label}] Bundled Workstation root check failed (status={root_status})"
                )

            asset_match = re.search(r'src="(/assets/[^"]+\.js)"', root_html)
            if asset_match is None:
                raise RuntimeError(f"[{label}] Could not find bundled JS script tag in index.html")
            asset_path = asset_match.group(1)
            asset_status, asset_body = _http_get(f"{base_url}{asset_path}")
            if asset_status != 200 or len(asset_body) < 100:
                raise RuntimeError(
                    f"[{label}] Bundled JS asset check failed for {asset_path} (status={asset_status})"
                )

            unauth_status, _ = _http_get(f"{base_url}/api/fs/browse")
            if unauth_status != 401:
                raise RuntimeError(
                    f"[{label}] Expected unauthenticated /api/fs/browse to return 401, got {unauth_status}"
                )
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

        return {
            "distribution": dist_path.name,
            "version_output": version_out,
            "doctor_healthy": True,
            "mcp_tool_count": mcp_count,
            "workstation_health_version": health_data["version"],
            "workstation_root_status": root_status,
            "workstation_asset_checked": asset_path,
            "workstation_unauth_fs_status": unauth_status,
        }


def verify_release(
    *,
    repo: str,
    release_tag: str,
    output_dir: Path,
    github_output: Path | None = None,
) -> dict[str, Any]:
    match = TAG_PATTERN.fullmatch(release_tag.strip())
    if match is None:
        raise RuntimeError(
            f"Invalid release tag format {release_tag!r}; expected semantic version tag like v1.0.1"
        )
    expected_version = match.group(1)
    expected_wheel = f"repodna_engine-{expected_version}-py3-none-any.whl"
    expected_sdist = f"repodna_engine-{expected_version}.tar.gz"
    expected_checksums = "SHA256SUMS.txt"

    release_json = json.loads(
        _run(
            [
                "gh",
                "release",
                "view",
                release_tag,
                "--repo",
                repo,
                "--json",
                "tagName,isDraft,isPrerelease,targetCommitish,assets,url",
            ]
        ).stdout
    )
    if release_json.get("tagName") != release_tag:
        raise RuntimeError(
            f"Release tag mismatch: expected {release_tag!r}, got {release_json.get('tagName')!r}"
        )
    if release_json.get("isDraft") is not False:
        raise RuntimeError(f"Release {release_tag} is a draft; refusing to publish")
    if release_json.get("isPrerelease") is not False:
        raise RuntimeError(f"Release {release_tag} is a prerelease; refusing to publish")

    commit_sha = _run(
        ["gh", "api", f"repos/{repo}/commits/{release_tag}", "--jq", ".sha"]
    ).stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        raise RuntimeError(f"Could not resolve valid 40-char commit SHA for tag {release_tag}: {commit_sha!r}")

    assets_by_name: dict[str, dict[str, Any]] = {}
    unexpected_python_dists: list[str] = []
    for asset in release_json.get("assets", []):
        name = str(asset.get("name", ""))
        assets_by_name[name] = asset
        if name.endswith(DIST_SUFFIXES) and name not in {expected_wheel, expected_sdist}:
            unexpected_python_dists.append(name)

    if unexpected_python_dists:
        raise RuntimeError(
            f"Unexpected Python distribution assets found in release {release_tag}: {unexpected_python_dists}"
        )

    for required in (expected_wheel, expected_sdist, expected_checksums):
        if required not in assets_by_name:
            raise RuntimeError(f"Release {release_tag} is missing required asset: {required}")

    output_dir.mkdir(parents=True, exist_ok=True)
    for existing in output_dir.iterdir():
        if existing.is_file():
            existing.unlink()

    with tempfile.TemporaryDirectory(prefix="repodna-release-dl-") as dl_tmp:
        dl_dir = Path(dl_tmp)
        _run(
            [
                "gh",
                "release",
                "download",
                release_tag,
                "--repo",
                repo,
                "--dir",
                str(dl_dir),
                "--pattern",
                expected_wheel,
                "--pattern",
                expected_sdist,
                "--pattern",
                expected_checksums,
            ]
        )

        downloaded_files = sorted(p.name for p in dl_dir.iterdir() if p.is_file())
        if downloaded_files != sorted([expected_wheel, expected_sdist, expected_checksums]):
            raise RuntimeError(
                f"Downloaded unexpected files: {downloaded_files}"
            )

        checksums_path = dl_dir / expected_checksums
        checksums_map = _parse_checksums(checksums_path)

        # Verify SHA256SUMS.txt digest against GitHub Release API digest
        checksums_actual = _sha256_file(checksums_path)
        checksums_gh_digest = str(assets_by_name[expected_checksums].get("digest", ""))
        if checksums_gh_digest != f"sha256:{checksums_actual}":
            raise RuntimeError(
                f"SHA256SUMS.txt digest mismatch against GitHub asset digest: "
                f"actual=sha256:{checksums_actual}, github={checksums_gh_digest}"
            )

        verified_digests: dict[str, str] = {}
        for filename in (expected_wheel, expected_sdist):
            src = dl_dir / filename
            actual_sha = _sha256_file(src)
            if filename not in checksums_map:
                raise RuntimeError(f"{filename} missing from SHA256SUMS.txt")
            if checksums_map[filename] != actual_sha:
                raise RuntimeError(
                    f"{filename} SHA-256 mismatch against SHA256SUMS.txt: "
                    f"actual={actual_sha}, expected={checksums_map[filename]}"
                )
            gh_digest = str(assets_by_name[filename].get("digest", ""))
            if gh_digest != f"sha256:{actual_sha}":
                raise RuntimeError(
                    f"{filename} SHA-256 mismatch against GitHub Release asset digest: "
                    f"actual=sha256:{actual_sha}, github={gh_digest}"
                )
            shutil.copy2(src, output_dir / filename)
            verified_digests[filename] = actual_sha

    staged_files = sorted(p.name for p in output_dir.iterdir() if p.is_file())
    if staged_files != sorted([expected_wheel, expected_sdist]):
        raise RuntimeError(f"Output directory contains unexpected files: {staged_files}")

    wheel_path = output_dir / expected_wheel
    sdist_path = output_dir / expected_sdist

    wheel_contents = _inspect_wheel(wheel_path, expected_version)
    sdist_contents = _inspect_sdist(sdist_path, expected_version)

    twine_res = _run([sys.executable, "-m", "twine", "check", "--strict", str(wheel_path), str(sdist_path)])

    wheel_install = _verify_clean_install(wheel_path, expected_version, "wheel")
    sdist_install = _verify_clean_install(sdist_path, expected_version, "sdist")

    summary: dict[str, Any] = {
        "repository": repo,
        "release_tag": release_tag,
        "release_url": release_json.get("url"),
        "version": expected_version,
        "commit_sha": commit_sha,
        "wheel": {
            "filename": expected_wheel,
            "sha256": verified_digests[expected_wheel],
            "contents": wheel_contents,
            "clean_install": wheel_install,
        },
        "sdist": {
            "filename": expected_sdist,
            "sha256": verified_digests[expected_sdist],
            "contents": sdist_contents,
            "clean_install": sdist_install,
        },
        "twine_strict": twine_res.stdout.strip(),
    }

    if github_output is not None:
        with github_output.open("a", encoding="utf-8") as handle:
            handle.write(f"release_tag={release_tag}\n")
            handle.write(f"version={expected_version}\n")
            handle.write(f"commit_sha={commit_sha}\n")
            handle.write(f"wheel_name={expected_wheel}\n")
            handle.write(f"wheel_sha256={verified_digests[expected_wheel]}\n")
            handle.write(f"sdist_name={expected_sdist}\n")
            handle.write(f"sdist_sha256={verified_digests[expected_sdist]}\n")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify existing GitHub Release Python distributions prior to PyPI publication."
    )
    parser.add_argument("--repo", required=True, help="GitHub repository in owner/name format")
    parser.add_argument("--tag", required=True, help="Published GitHub Release tag (e.g. v1.0.1)")
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="Directory where ONLY the verified wheel and sdist will be staged",
    )
    parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="Optional path to $GITHUB_OUTPUT file",
    )
    args = parser.parse_args()

    summary = verify_release(
        repo=args.repo,
        release_tag=args.tag,
        output_dir=args.output_dir,
        github_output=args.github_output,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
