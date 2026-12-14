#!/usr/bin/env python3
"""Reuse verified explanations from a previous HTML and outline the remaining work."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import json
import sys

from render import outline, read_json, validate_analysis, validate_snapshot
from report_state import capture_dependencies, read_report_state


LINE_REFERENCE = re.compile(r"第\s*\d+\s*(?:[–-]\s*\d+\s*)?行|\b(?:line\s+|L)\d+|:\d+\b", re.IGNORECASE)


def files_by_scope(snapshot, include_revisions):
    for group in snapshot["groups"]:
        scope = (group["label"], group.get("source"))
        if include_revisions:
            scope += (group["old_ref"], group["new_ref"])
        for file in group["files"]:
            yield (*scope, file["old_path"], file["new_path"]), file


def file_index(snapshot, include_revisions):
    files = defaultdict(list)
    for scope, file in files_by_scope(snapshot, include_revisions):
        files[scope].append(file)
    return files


def fingerprint(hunk):
    return hunk["hint"], tuple((row["kind"], row["text"], row.get("note")) for row in hunk["rows"])


def hunk_index(file):
    hunks = defaultdict(list)
    for hunk in file["hunks"]:
        hunks[fingerprint(hunk)].append(hunk)
    return hunks


def overlaps(current, previous):
    for side in ("old", "new"):
        left = [row[side] for row in current["rows"] if row[side] is not None]
        right = [row[side] for row in previous["rows"] if row[side] is not None]
        if left and right:
            return max(min(left), min(right)) <= min(max(left), max(right))
    return False


def match_snapshot(previous, current):
    statuses = {}
    rows, hunks, shifted = {}, {}, set()
    same_origin = previous.get("origin") and previous["origin"] == current.get("origin")
    old_files = file_index(previous, include_revisions=False) if same_origin else {}
    old_versions = file_index(previous, include_revisions=True) if same_origin else {}
    new_versions = file_index(current, include_revisions=True)
    for scope, file in files_by_scope(current, include_revisions=True):
        related = old_files.get((*scope[:2], *scope[-2:]), [])
        exact = old_versions.get(scope, [])
        prior = exact[0] if len(exact) == len(new_versions[scope]) == 1 else None
        old_hunks, new_hunks = hunk_index(prior) if prior else {}, hunk_index(file)
        for event in file["events"]:
            statuses[event["id"]] = "updated" if related else "new"
        for hunk in file["hunks"]:
            key = fingerprint(hunk)
            options = old_hunks.get(key, [])
            match = options[0] if len(options) == len(new_hunks[key]) == 1 else None
            touched = match or any(overlaps(hunk, old) for old_file in related for old in old_file["hunks"])
            for row in hunk["rows"]:
                if row["kind"] != "context":
                    statuses[row["id"]] = "updated" if touched else "new"
            if match:
                hunks[match["id"]] = hunk
                for old, new in zip(match["rows"], hunk["rows"]):
                    if old["kind"] != "context":
                        rows[old["id"]] = new["id"]
                        if (old["old"], old["new"]) != (new["old"], new["new"]):
                            shifted.add(old["id"])
    return statuses, rows, hunks, shifted


def refresh_outline(state, current, repo):
    previous, analysis = state.get("snapshot"), state.get("analysis")
    previous_index = validate_snapshot(previous)
    previous_coverage = validate_analysis(analysis, previous_index)
    current_index = validate_snapshot(current)
    draft = outline(current_index)
    statuses, row_map, hunk_map, shifted = match_snapshot(previous, current)

    candidates = []
    for block in analysis.get("blocks", []):
        ids = block["ids"]
        if all(identifier in row_map for identifier in ids):
            moved = any(identifier in shifted for identifier in ids)
            if not moved or not LINE_REFERENCE.search(block["text"] + " " + block.get("title", "")):
                candidates.append((block, {**block, "ids": [row_map[identifier] for identifier in ids]}))
    fingerprints = capture_dependencies(current, [new for _, new in candidates], repo)
    prior_dependencies = state.get("dependencies", {})
    if not isinstance(prior_dependencies, dict):
        raise ValueError("旧报告的依赖校验数据无效")

    reused_blocks = []
    reused_rows = set()
    for old, new in candidates:
        prior = prior_dependencies.get(old["ids"][0])
        actual = fingerprints.get(new["ids"][0])
        if prior is not None and prior == actual:
            reused_blocks.append(new)
            reused_rows.update(old["ids"])

    omissions = {
        row_map[identifier]: category
        for identifier, category in previous_coverage.omitted.items() if identifier in row_map
    }
    reused_ids = {row_map[identifier] for identifier in reused_rows} | omissions.keys()
    for identifier in reused_ids:
        statuses[identifier] = "reused"

    for old_hunk, new_hunk in hunk_map.items():
        annotation = analysis.get("hunks", {}).get(old_hunk)
        if annotation and new_hunk["id"] in draft["hunks"]:
            items = [row["id"] for row in new_hunk["rows"] if row["kind"] != "context"]
            unchanged = all(identifier in reused_ids for identifier in items) and not any(
                identifier in shifted for identifier in previous_index.hunks[old_hunk]
            )
            draft["hunks"][new_hunk["id"]] = annotation if unchanged else {"location": annotation["location"]}

    pending = []
    for block in draft["blocks"]:
        remaining = [identifier for identifier in block["ids"] if identifier not in reused_ids]
        if remaining:
            pending.append({"ids": remaining, "text": ""})
    draft["blocks"] = reused_blocks + pending
    draft["omissions"] = omissions
    for hunk_id, items in current_index.hunks.items():
        if items and all(identifier in omissions for identifier in items) and not draft["hunks"][hunk_id]["location"]:
            del draft["hunks"][hunk_id]
    draft["topics"] = []
    for topic in analysis.get("topics", []):
        links = topic["links"]
        member_ids = [member["id"] for member in links]
        references = topic["title"] + " " + topic["impact"] + " " + " ".join(member["role"] for member in links)
        if all(identifier in reused_rows for identifier in member_ids) and (
            not any(identifier in shifted for identifier in member_ids) or not LINE_REFERENCE.search(references)
        ):
            draft["topics"].append({**topic, "links": [{**member, "id": row_map[member["id"]]} for member in links]})

    draft["title"] = analysis["title"]
    if not statuses:
        draft["summary"] = "当前范围内没有可解释的变更。"
    elif len(reused_ids) == len(statuses) == len(previous_index.rows) + len(previous_index.events):
        draft["summary"] = analysis["summary"]
    draft["refresh"] = statuses
    return draft


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous_report", type=Path)
    parser.add_argument("current_snapshot", type=Path)
    parser.add_argument("--repo", type=Path, default=Path("."), help="用于核对说明依赖的仓库或工作区")
    args = parser.parse_args()
    try:
        state = read_report_state(args.previous_report)
        draft = refresh_outline(state, read_json(args.current_snapshot), args.repo)
        print(json.dumps(draft, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"refresh.py: {exc}\n")


if __name__ == "__main__":
    main()
