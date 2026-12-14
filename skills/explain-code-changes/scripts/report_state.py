"""Store the validated analysis and dependency checks in an offline report."""

import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import zlib


STATE_TAG = re.compile(
    r'<script id="explain-report-state" type="application/octet-stream">([A-Za-z0-9+/=]+)</script>'
)
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
ANALYSIS_FIELDS = ("title", "summary", "hunks", "blocks", "explanations", "omissions", "topics")


def workspace_id(repo):
    return sha256(os.fsencode(Path(repo).resolve())).hexdigest()


def workspace_root(path):
    repo = Path(path).resolve()
    if not repo.is_dir():
        return repo
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
            capture_output=True, check=False, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
        )
    except OSError:
        return repo
    if result.returncode == 0:
        return Path(os.fsdecode(result.stdout.removesuffix(b"\n"))).resolve()
    return repo


def dependency_path(path):
    if not isinstance(path, str) or not path.strip() or "\0" in path:
        return None
    relative = Path(path)
    if relative.is_absolute() or relative.drive or relative == Path(".") or ".." in relative.parts:
        return None
    return relative


def file_fingerprint(repo, ref, path):
    relative = dependency_path(path)
    if relative is None:
        return None
    if ref == "EMPTY":
        return "empty"
    if ref == "WORKTREE":
        target = repo / relative
        try:
            if target.resolve() != target or not target.is_file():
                return None
            with target.open("rb") as content:
                digest = sha256()
                for chunk in iter(lambda: content.read(65536), b""):
                    digest.update(chunk)
                return f"{os.fstat(content.fileno()).st_mode:o}:{digest.hexdigest()}"
        except (OSError, RuntimeError):
            return None
    if ref == "INDEX":
        revision = f":{relative.as_posix()}"
    elif re.fullmatch(r"INDEX_STAGE_[123]", ref):
        revision = f":{ref[-1]}:{relative.as_posix()}"
    elif COMMIT.fullmatch(ref):
        revision = f"{ref}:{relative.as_posix()}"
    else:
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--end-of-options", revision],
            capture_output=True, check=False, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
        )
    except OSError:
        return None
    return result.stdout.decode("ascii").strip() if result.returncode == 0 else None


def row_refs(snapshot):
    return {
        row["id"]: (group["old_ref"], group["new_ref"])
        for group in snapshot["groups"] for file in group["files"]
        for hunk in file["hunks"] for row in hunk["rows"]
    }


def capture_dependencies(snapshot, blocks, repo):
    origin = snapshot.get("origin")
    if not origin:
        return {}
    workspace = workspace_root(repo)
    available = origin["workspace"] == workspace_id(workspace)
    refs = row_refs(snapshot)
    fingerprints, cache = {}, {}
    for block in blocks:
        if "depends_on" not in block:
            continue
        identifier = block["ids"][0]
        dependencies = sorted(set(block["depends_on"]))
        if not dependencies:
            fingerprints[identifier] = {}
        elif available:
            paths = {}
            for path in dependencies:
                versions = []
                for ref in refs[identifier]:
                    key = (ref, path)
                    if key not in cache:
                        cache[key] = file_fingerprint(workspace, ref, path)
                    versions.append(cache[key])
                paths[path] = versions
            if all(None not in versions for versions in paths.values()):
                fingerprints[identifier] = paths
    return fingerprints


def report_state(snapshot, analysis, repo):
    retained = {key: analysis[key] for key in ANALYSIS_FIELDS if key in analysis}
    state = {
        "version": 1,
        "snapshot": snapshot,
        "analysis": retained,
        "dependencies": capture_dependencies(snapshot, retained.get("blocks", []), repo),
    }
    binary = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
    encoded = base64.b64encode(zlib.compress(binary)).decode("ascii")
    return f'<script id="explain-report-state" type="application/octet-stream">{encoded}</script>'


def read_report_state(path):
    match = STATE_TAG.search(path.read_text(encoding="utf-8"))
    if not match:
        raise ValueError("该 HTML 未包含刷新数据。请用新版 Skill 从当前改动收集快照并生成一次报告")
    try:
        payload = zlib.decompress(base64.b64decode(match[1], validate=True))
        state = json.loads(payload)
    except (ValueError, OSError, zlib.error) as exc:
        raise ValueError("该 HTML 的刷新数据无法读取") from exc
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("该 HTML 的刷新数据版本不受支持")
    return state
