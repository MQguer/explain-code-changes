#!/usr/bin/env python3
"""Check explanation coverage and render a self-contained HTML report."""

import argparse
from collections import Counter
from dataclasses import dataclass
from html import escape
from itertools import groupby, zip_longest
import json
from pathlib import Path
import re
from string import Template
import sys
from tempfile import NamedTemporaryFile

from report_state import dependency_path, report_state


TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "report.html"
VIEWS = ("paired", "split", "unified", "reading")
ROW_LABELS = {
    "add": ("+", "新增"),
    "delete": ("−", "删除"),
    "context": (" ", "上下文"),
    "selected": ("•", "选中"),
}
OMISSION_LABELS = {
    "imports": "导入调整",
    "service-wiring": "服务装配",
    "tests": "测试改动",
    "docs": "文档改动",
    "formatting": "格式调整",
}
SAFE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
FLUENT_CALL = re.compile(r"^\s*(?:\?\.|\.)[A-Za-z_$][\w$]*\s*\(")
SQL_PREDICATE = re.compile(r"^\s*(WHERE|ON|AND|OR)\b", re.IGNORECASE)
ASSIGNMENT = re.compile(r"^\s*(?:[\w.<>,?\[\]$]+\s+)*([A-Za-z_$][\w$]*)\s*=(?!=)")
STATEMENT_WORD = re.compile(r"^\s*(return|yield|throw|raise|else\s+if|if|elif|while|WHERE|ON|AND|OR)\b")
CALL_TARGET = re.compile(r"^\s*([A-Za-z_$][\w$.]*)\s*\(")
QUOTED_TEXT = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//.*$|#.*$''')
REFRESH_LABELS = {"new": "本次新增", "updated": "本次更新", "reused": "沿用说明"}


@dataclass
class SnapshotIndex:
    files: dict
    hunks: dict
    rows: dict
    events: list


@dataclass
class Explanation:
    anchor: str
    text: str
    title: str = ""


@dataclass
class Coverage:
    explained: dict
    omitted: dict


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 对象包含重复键 {key!r}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"JSON 包含无效常量 {value!r}")


def read_json(path):
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def object_value(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} 必须是 JSON 对象")
    return value


def list_value(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} 必须是 JSON 数组")
    return value


def string_value(value, name, nonblank=False):
    if not isinstance(value, str) or (nonblank and not value.strip()):
        requirement = "非空字符串" if nonblank else "字符串"
        raise ValueError(f"{name} 必须是{requirement}")
    return value


def claim_id(item, name, used):
    identifier = item.get("id")
    if not isinstance(identifier, str) or not SAFE_ID.fullmatch(identifier):
        raise ValueError(f"{name}.id 格式无效")
    if identifier in used:
        raise ValueError(f"快照包含重复 ID {identifier!r}")
    used.add(identifier)
    return identifier


def validate_snapshot(snapshot):
    object_value(snapshot, "快照")
    string_value(snapshot.get("scope"), "scope")
    for note in list_value(snapshot.get("notes"), "notes"):
        string_value(note, "notes[]")
    if "origin" in snapshot:
        origin = object_value(snapshot["origin"], "origin")
        for field in ("workspace", "mode"):
            string_value(origin.get(field), f"origin.{field}", nonblank=True)

    used_ids = set()
    index = SnapshotIndex({}, {}, {}, [])
    for group in list_value(snapshot.get("groups"), "groups"):
        object_value(group, "变更组")
        for field in ("label", "old_ref", "new_ref"):
            string_value(group.get(field), f"变更组.{field}")
        if "source" in group:
            string_value(group["source"], "变更组.source", nonblank=True)
        for file in list_value(group.get("files"), "变更组.files"):
            identifier = claim_id(object_value(file, "文件"), "文件", used_ids)
            file_items = index.files[identifier] = []
            if "old_path" not in file or "new_path" not in file:
                raise ValueError(f"{identifier} 缺少 old_path 或 new_path 字段")
            paths = [file["old_path"], file["new_path"]]
            if all(path is None for path in paths):
                raise ValueError(f"{identifier} 缺少文件路径")
            for path in paths:
                if path is not None:
                    if not string_value(path, f"{identifier} 的路径"):
                        raise ValueError(f"{identifier} 的文件路径不能为空")

            for event in list_value(file.get("events"), f"{identifier}.events"):
                event_id = claim_id(object_value(event, "文件事件"), "文件事件", used_ids)
                string_value(event.get("detail"), f"{event_id}.detail", nonblank=True)
                file_items.append(event_id)
                index.events.append(event_id)

            for hunk in list_value(file.get("hunks"), f"{identifier}.hunks"):
                hunk_id = claim_id(object_value(hunk, "片段"), "片段", used_ids)
                hunk_items = index.hunks[hunk_id] = []
                string_value(hunk.get("hint"), f"{hunk_id}.hint")
                string_value(hunk.get("header"), f"{hunk_id}.header")
                for row in list_value(hunk.get("rows"), f"{hunk_id}.rows"):
                    row_id = claim_id(object_value(row, "代码行"), "代码行", used_ids)
                    kind = string_value(row.get("kind"), f"{row_id}.kind")
                    if kind not in ROW_LABELS:
                        raise ValueError(f"{row_id}.kind 无效")
                    for side in ("old", "new"):
                        if side not in row:
                            raise ValueError(f"{row_id} 缺少 {side} 行号字段")
                        number = row[side]
                        if number is not None and (type(number) is not int or number < 1):
                            raise ValueError(f"{row_id}.{side} 必须是正整数或 null")
                    old, new = row.get("old"), row.get("new")
                    if (
                        (old is None and new is None)
                        or (kind == "add" and old is not None)
                        or (kind == "delete" and new is not None)
                    ):
                        raise ValueError(f"{row_id} 的行号与变化类型不一致")
                    string_value(row.get("text"), f"{row_id}.text")
                    if "note" in row:
                        string_value(row["note"], f"{row_id}.note")
                    if kind != "context":
                        hunk_items.append(row_id)
                        index.rows[row_id] = hunk_id
                file_items.extend(hunk_items)
    return index


def listed_ids(ids):
    return ", ".join(repr(identifier) for identifier in sorted(ids)[:20])


def claim_coverage(owners, identifier, field):
    if identifier in owners:
        raise ValueError(f"{identifier} 被重复覆盖 ({owners[identifier]}, {field})")
    owners[identifier] = field


def validate_annotations(annotations, index, explained):
    unknown = annotations.keys() - index.hunks.keys()
    if unknown:
        raise ValueError(f"hunks 含未知片段 ID ({listed_ids(unknown)})")
    required = {index.rows[identifier] for identifier in explained if identifier in index.rows}
    missing = required - annotations.keys()
    if missing:
        raise ValueError(f"hunks 缺少 {len(missing)} 项定位 ({listed_ids(missing)})")
    for identifier, hunk in annotations.items():
        prefix = f"hunks.{identifier}"
        object_value(hunk, prefix)
        string_value(hunk.get("location"), f"{prefix}.location", nonblank=True)
        for field in ("overview", "evidence"):
            if field in hunk:
                string_value(hunk[field], f"{prefix}.{field}")
        for snippet in list_value(hunk.get("related", []), f"{prefix}.related"):
            object_value(snippet, f"{prefix}.related[]")
            for field in ("label", "source", "code"):
                string_value(snippet.get(field), f"{prefix}.related[].{field}", nonblank=True)


def validate_analysis(analysis, index):
    object_value(analysis, "分析")
    for field in ("title", "summary"):
        string_value(analysis.get(field), field, nonblank=True)
    owners = {}
    coverage = Coverage({}, {})
    leaves = index.rows.keys() | set(index.events)
    row_files = {identifier: file_id for file_id, items in index.files.items() for identifier in items}
    for number, block in enumerate(list_value(analysis.get("blocks", []), "blocks"), start=1):
        field = f"blocks[{number}]"
        object_value(block, field)
        ids = list_value(block.get("ids"), f"{field}.ids")
        if not ids:
            raise ValueError(f"{field}.ids 至少需要一条变更行或指定行")
        body = string_value(block.get("text"), f"{field}.text", nonblank=True)
        title = string_value(block.get("title", ""), f"{field}.title")
        if "depends_on" in block:
            for dependency in list_value(block["depends_on"], f"{field}.depends_on"):
                if dependency_path(dependency) is None:
                    raise ValueError(f"{field}.depends_on 只接受仓库内的相对文件路径")
        file_ids = set()
        for identifier in ids:
            string_value(identifier, f"{field}.ids[]", nonblank=True)
            if identifier not in index.rows:
                raise ValueError(f"{field} 包含未知或不可解释的代码行 ID {identifier!r}")
            claim_coverage(owners, identifier, field)
            file_ids.add(row_files[identifier])
        if len(file_ids) != 1:
            raise ValueError(f"{field} 的行必须属于同一个文件记录")
        explanation = Explanation(f"explain-{ids[0]}", body, title.strip())
        coverage.explained.update(dict.fromkeys(ids, explanation))

    for identifier, body in object_value(analysis.get("explanations", {}), "explanations").items():
        field = f"explanations.{identifier}"
        if identifier not in leaves:
            raise ValueError(f"{field} 包含未知或不可解释的行或事件 ID")
        claim_coverage(owners, identifier, field)
        coverage.explained[identifier] = Explanation(
            f"explain-{identifier}", string_value(body, field, nonblank=True)
        )

    for identifier, category in object_value(analysis.get("omissions", {}), "omissions").items():
        field = f"omissions.{identifier}"
        string_value(category, field, nonblank=True)
        if category not in OMISSION_LABELS:
            raise ValueError(f"{field} 的类别无效 ({category!r})")
        if identifier in index.files:
            targets = index.files[identifier]
        elif identifier in index.hunks:
            targets = index.hunks[identifier]
        elif identifier in leaves:
            targets = [identifier]
        else:
            raise ValueError(f"{field} 包含未知或不可记录的文件、片段、行或事件 ID")
        if not targets:
            raise ValueError(f"{field} 没有可记录的行或文件事件")
        for target in targets:
            claim_coverage(owners, target, field)
            coverage.omitted[target] = category

    missing = leaves - owners.keys()
    if missing:
        raise ValueError(f"覆盖缺少 {len(missing)} 项变更行或文件事件 ({listed_ids(missing)})")
    validate_annotations(object_value(analysis.get("hunks", {}), "hunks"), index, coverage.explained)
    validate_topics(analysis.get("topics", []), coverage)
    for identifier, status in object_value(analysis.get("refresh", {}), "refresh").items():
        if identifier not in leaves or string_value(status, f"refresh.{identifier}") not in REFRESH_LABELS:
            raise ValueError(f"refresh.{identifier} 包含未知 ID 或状态")
    return coverage


def validate_topics(topics, coverage):
    for number, topic in enumerate(list_value(topics, "topics"), 1):
        field = f"topics[{number}]"
        object_value(topic, field)
        for key in ("title", "impact"):
            string_value(topic.get(key), f"{field}.{key}", nonblank=True)
        links = list_value(topic.get("links"), f"{field}.links")
        if not links:
            raise ValueError(f"{field}.links 至少需要一个代码说明链接")
        seen = set()
        for link in links:
            object_value(link, f"{field}.links[]")
            identifier = string_value(link.get("id"), f"{field}.links[].id", nonblank=True)
            string_value(link.get("role"), f"{field}.links[].role", nonblank=True)
            if identifier not in coverage.explained:
                raise ValueError(f"{field} 指向没有正文说明的 ID {identifier!r}")
            if identifier in seen:
                raise ValueError(f"{field} 包含重复链接 {identifier!r}")
            seen.add(identifier)


def outline(index):
    return {
        "title": "",
        "summary": "",
        "hunks": {identifier: {"location": ""} for identifier, ids in index.hunks.items() if ids},
        "blocks": [{"ids": ids, "text": ""} for ids in index.hunks.values() if ids],
        "explanations": {identifier: "" for identifier in index.events},
        "omissions": {},
        "topics": [],
    }


def prose(value):
    return escape(value).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def file_title(file):
    old, new = file["old_path"], file["new_path"]
    if old is not None and new is not None and old != new:
        return (
            f'<code class="path-old">{escape(old)}</code> '
            f'<span aria-hidden="true">→</span><span class="sr-only"> 移至 </span> '
            f'<code class="path-new">{escape(new)}</code>'
        )
    return f"<code>{escape(new if new is not None else old)}</code>"


def report_toc(groups):
    items = []
    for index, group in enumerate(groups, start=1):
        files = "".join(
            f'<li><a href="#file-{file["id"]}">{file_title(file)}</a></li>'
            for file in group["files"]
        )
        label = escape(group["label"] or f"变更组 {index}")
        items.append(
            f'<li><a href="#group-{index}">{label}</a>'
            f'<ol>{files}</ol></li>'
        )
    if items:
        return f'<ol class="toc-list">{"".join(items)}</ol>'
    return '<p class="empty-state">所选范围没有文件变更。</p>'


def refresh_badge(identifiers, refresh):
    statuses = {refresh.get(identifier) for identifier in identifiers}
    for status in ("updated", "new", "reused"):
        if status in statuses:
            return f'<span class="refresh-status is-{status}">{REFRESH_LABELS[status]}</span>'
    return ""


def fallback_topics(groups, annotations, coverage, refresh):
    choices = []
    seen = set()
    for group in groups:
        for file in group["files"]:
            for hunk in file["hunks"]:
                location = hunk_location(hunk, annotations.get(hunk["id"], {}))
                for row in hunk["rows"]:
                    identifier = row["id"]
                    explanation = coverage.explained.get(identifier)
                    if not explanation or explanation.anchor in seen:
                        continue
                    seen.add(explanation.anchor)
                    position = f'新行 {row["new"]}' if row["new"] is not None else f'旧行 {row["old"]}'
                    choices.append({
                        "title": explanation.title or location,
                        "impact": "",
                        "links": [{"id": identifier, "role": position}],
                    })
    choices.sort(key=lambda topic: refresh.get(topic["links"][0]["id"]) == "reused")
    return choices[:5]


def report_topics(groups, analysis, coverage, index):
    refresh = analysis.get("refresh", {})
    topics = analysis.get("topics") or fallback_topics(groups, analysis.get("hunks", {}), coverage, refresh)
    if not topics:
        return ""

    files = {identifier: file for group in groups for file in group["files"] for identifier in index.files[file["id"]]}
    items = []
    for topic in topics:
        links = []
        seen = set()
        for member in topic["links"]:
            identifier = member["id"]
            anchor = coverage.explained[identifier].anchor
            if anchor in seen:
                continue
            seen.add(anchor)
            links.append(
                f'<li><a href="#{anchor}">{prose(member["role"])}'
                f'<span>{file_title(files[identifier])}</span></a></li>'
            )
        badge = refresh_badge((member["id"] for member in topic["links"]), refresh)
        first = coverage.explained[topic["links"][0]["id"]].anchor
        impact = f'<p>{prose(topic["impact"])}</p>' if topic["impact"] else ""
        items.append(
            f'<li class="change-topic"><h3><a href="#{first}">{prose(topic["title"])}</a> {badge}</h3>'
            f'{impact}<ul>{"".join(links)}</ul></li>'
        )
    return (
        '<nav class="change-guide" aria-labelledby="change-guide-title">'
        '<h2 id="change-guide-title">变更导览</h2>'
        f'<ul class="change-topics">{"".join(items)}</ul></nav>'
    )


def report_stats(groups, coverage):
    counts = Counter()
    for group in groups:
        for file in group["files"]:
            counts["file"] += 1
            counts["event"] += len(file["events"])
            for hunk in file["hunks"]:
                counts.update(row["kind"] for row in hunk["rows"])
    stats = [(len(groups), "变更组"), (counts["file"], "文件记录")]
    for kind, label in (("add", "新增行"), ("delete", "删除行"), ("selected", "选中行"), ("event", "文件事件")):
        if counts[kind]:
            stats.append((counts[kind], label))
    badges = "".join(f'<span class="stat"><strong>{number}</strong> {label}</span>' for number, label in stats)
    if coverage.explained or coverage.omitted:
        badges += f'<span class="stat">已说明 <strong>{len(coverage.explained)}</strong> 项</span>'
        badges += f'<span class="stat">仅记录 <strong>{len(coverage.omitted)}</strong> 项</span>'
    return badges


def report_notes(notes):
    if not notes:
        return ""
    body = "".join(f"<li>{prose(note)}</li>" for note in notes)
    return f'<section class="scope-notes"><h2>范围说明</h2><ul>{body}</ul></section>'


def group_refs(group):
    old, new = group["old_ref"], group["new_ref"]
    if old and old == new:
        return f'<p class="group-refs"><span>来源 <code>{escape(old)}</code></span></p>'
    parts = [
        f'<span>{label} <code>{escape(ref)}</code></span>'
        for label, ref in (("旧版", old), ("新版", new))
        if ref
    ]
    if parts:
        return f'<p class="group-refs">{" ".join(parts)}</p>'
    return ""


def explained_side(row, side):
    return (
        row["kind"] == "add" and side == "new"
        or row["kind"] == "delete" and side == "old"
        or row["kind"] == "selected" and (side == "new" or row["new"] is None)
    )


def line_cell(row, side, view, coverage):
    number = row[side] if row is not None else None
    if number is None:
        return '<td class="diff-line is-empty"></td>'
    kind = row["kind"]
    label = ROW_LABELS[kind][1]
    value = str(number)
    anchor = ""
    recorded = ""
    if explained_side(row, side):
        identifier = row["id"]
        explanation = coverage.explained.get(identifier)
        if explanation:
            anchor = f' id="diff-{view}-{identifier}"'
            value = f'<a href="#{explanation.anchor}" aria-label="查看{label}行 {number} 的说明">{number}</a>'
        else:
            category = OMISSION_LABELS[coverage.omitted[identifier]]
            recorded = " is-recorded"
            value = (
                f'<span title="仅记录 · {category}">{number}'
                f'<span class="sr-only">，仅记录，{category}</span></span>'
            )
    return f'<td{anchor} class="diff-line is-{kind}{recorded}">{value}</td>'


def code_cell(row):
    if row is None:
        return '<td class="diff-code is-empty"></td>'
    kind = row["kind"]
    mark = ROW_LABELS[kind][0]
    note = row.get("note")
    suffix = f'<span class="diff-note">{prose(note)}</span>' if note else ""
    return (
        f'<td class="diff-code is-{kind}"><span class="diff-mark" aria-hidden="true">{mark}</span>'
        f'<code>{escape(row["text"])}</code>{suffix}</td>'
    )


def split_rows(rows):
    for is_edit, block in groupby(rows, key=lambda row: row["kind"] in ("add", "delete")):
        if is_edit:
            block = list(block)
            old_rows = (row for row in block if row["kind"] == "delete")
            new_rows = (row for row in block if row["kind"] == "add")
            yield from zip_longest(old_rows, new_rows)
        else:
            for row in block:
                yield (
                    row if row["old"] is not None else None,
                    row if row["new"] is not None else None,
                )


def diff_row(row, sides, view, coverage):
    if row is None or isinstance(row, str):
        css = "diff-segment" if isinstance(row, str) else "diff-gap"
        label = escape(row) if isinstance(row, str) else "⋯ 中间代码见完整差异"
        return f'<tr class="{css}"><td colspan="{len(sides) + 1}">{label}</td></tr>'
    cells = "".join(line_cell(row, side, view, coverage) for side in sides)
    return f'<tr class="is-{row["kind"]}">{cells}{code_cell(row)}</tr>'


def diff_table(rows, source_only, coverage, view):
    if not rows:
        return ""
    if view == "split":
        columns = ("行号", "旧版", "行号", "新版")
        label = "并排差异"
        body = "".join(
            f'<tr>{line_cell(left, "old", view, coverage)}{code_cell(left)}'
            f'{line_cell(right, "new", view, coverage)}{code_cell(right)}</tr>'
            for left, right in split_rows(rows)
        )
    else:
        columns = ("行号", "代码") if source_only else ("旧行", "新行", "代码")
        label = "指定源码" if source_only else "统一差异"
        sides = ("new",) if source_only else ("old", "new")
        body = "".join(diff_row(row, sides, view, coverage) for row in rows)
    headers = "".join(f'<th scope="col">{column}</th>' for column in columns)
    return (
        f'<table class="diff-table diff-{view}" aria-label="{label}">'
        f'<thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table>'
    )


def diff_panel(tables):
    return f'<div class="hunk-diff" tabindex="0" aria-label="代码，可横向滚动">{tables}</div>'


def report_diff(rows, source_only, coverage):
    if not rows:
        return ""
    views = ("source",) if source_only else ("split", "unified")
    return diff_panel("".join(diff_table(rows, source_only, coverage, view) for view in views))


def line_ranges(numbered):
    if not numbered:
        return
    start, identifier = numbered[0]
    end = start
    for number, row_id in numbered[1:]:
        if number == end + 1:
            end = number
        else:
            yield (str(start) if start == end else f"{start}–{end}"), identifier
            start = end = number
            identifier = row_id
    yield (str(start) if start == end else f"{start}–{end}"), identifier


def explanation_links(rows, source_only):
    labels = (
        ("delete", "old", "− 旧"),
        ("add", "new", "+ 新"),
        ("selected", "old", "• 旧"),
        ("selected", "new", "• 选中" if source_only else "• 新"),
    )
    views = ("source", "paired") if source_only else ("split", "unified", "paired")
    links = []
    for kind, side, label in labels:
        numbered = sorted(
            (row[side], row["id"]) for row in rows
            if row["kind"] == kind and row[side] is not None and explained_side(row, side)
        )
        for span, identifier in line_ranges(numbered):
            value = f"{label} {span}"
            links.extend(
                f'<a class="line-back line-back-{view} is-{kind}" href="#diff-{view}-{identifier}"'
                f' aria-label="返回代码行 {value}">{value}</a>'
                for view in views
            )
    return "".join(links)


def explained_blocks(rows, coverage):
    blocks = {}
    for row in rows:
        explanation = coverage.explained.get(row["id"])
        if explanation:
            blocks.setdefault(explanation.anchor, (explanation, []))[1].append(row)
    return blocks.values()


def is_context(row, omitted):
    return row["kind"] == "context" or (omitted.get(row["id"]) == "formatting" and not row["text"].strip())


def continues_expression(previous, gap, current):
    if previous["kind"] != current["kind"]:
        return False
    before = previous["text"].rstrip()
    between = [row["text"].rstrip() for row in gap if row["text"].strip()]
    after = current["text"]
    if any(line.endswith((";", "}")) for line in [before, *between]):
        return False
    if FLUENT_CALL.match(after):
        return "(" in before and all(FLUENT_CALL.match(line) for line in between)
    predicate = SQL_PREDICATE.match(after)
    if predicate and predicate[1].upper() in ("AND", "OR"):
        return bool(SQL_PREDICATE.match(before)) and all(SQL_PREDICATE.match(line) for line in between)
    if before.endswith(("(", "[", ",")) and after.strip():
        indent = len(before.expandtabs(4)) - len(before.lstrip().expandtabs(4))
        minimum = indent if before.endswith(",") else indent + 1
        return all(len(line.expandtabs(4)) - len(line.lstrip().expandtabs(4)) >= minimum
                   for line in [*between, after])
    return False


def singleton_runs(rows, single_lines, omitted):
    run, gap = [], []
    for row in rows:
        if row["id"] in single_lines:
            if gap and not continues_expression(run[-1], gap, row):
                yield run
                run = []
            run.append(row)
            gap = []
        elif run and len(gap) < 2 and is_context(row, omitted):
            gap.append(row)
        elif run:
            yield run
            run, gap = [], []
    if run:
        yield run


def statement_key(text):
    for kind, pattern in (("keyword", STATEMENT_WORD), ("assignment", ASSIGNMENT), ("call", CALL_TARGET)):
        match = pattern.match(text)
        if match:
            return kind, match[1]
    return None


def statements(rows):
    chunks = []
    for row in rows:
        if chunks and continues_expression(chunks[-1][-1], [], row):
            chunks[-1].append(row)
        else:
            chunks.append([row])

    statements_with_keys = []
    for chunk in chunks:
        key = statement_key(chunk[0]["text"])
        if statements_with_keys and len(statements_with_keys[-1][0]) == 1:
            previous, previous_key = statements_with_keys[-1]
            if previous_key and previous_key[0] == "assignment" and previous_key != key:
                name = previous_key[1]
                pattern = rf"(?<![\w$.]){re.escape(name)}(?![\w$])"
                if any(re.search(pattern, QUOTED_TEXT.sub("", row["text"])) for row in chunk):
                    chunk = statements_with_keys.pop()[0] + chunk
        statements_with_keys.append((chunk, key))
    return statements_with_keys


def related_operations(rows):
    chunks = [(kind, chunk, key) for kind, block in groupby(rows, key=lambda row: row["kind"])
              for chunk, key in statements(block)]
    counts = Counter((kind, key) for kind, _, key in chunks if key and kind in ("add", "delete"))
    replacements = {key: chunk for kind, chunk, key in chunks if kind == "add" and key
                    and counts["add", key] == counts["delete", key] == 1}
    for kind, chunk, key in chunks:
        if key not in replacements or kind == "selected":
            yield chunk
        elif kind == "delete":
            yield chunk + replacements[key]


def merge_adjacent_line_explanations(groups, coverage):
    sizes = Counter(explanation.anchor for explanation in coverage.explained.values())
    single_lines = {
        identifier for identifier, explanation in coverage.explained.items()
        if sizes[explanation.anchor] == 1 and not explanation.title
    }
    explained = coverage.explained.copy()
    for group in groups:
        for file in group["files"]:
            for hunk in file["hunks"]:
                runs = singleton_runs(hunk["rows"], single_lines, coverage.omitted)
                for operation in (operation for rows in runs for operation in related_operations(rows)):
                    ids = [row["id"] for row in operation]
                    if len(ids) < 2:
                        continue
                    notes = dict.fromkeys(coverage.explained[identifier].text.strip() for identifier in ids)
                    anchor = coverage.explained[ids[0]].anchor
                    explained.update(dict.fromkeys(ids, Explanation(anchor, " ".join(notes))))
    return Coverage(explained, coverage.omitted)


def paired_snippet(rows, positions, block_rows, omitted):
    indexes = set()
    for row in block_rows:
        middle = positions[row["id"]]
        indexes.add(middle)
        for direction in (-1, 1):
            for distance in (1, 2):
                neighbor = middle + distance * direction
                if not 0 <= neighbor < len(rows) or not is_context(rows[neighbor], omitted):
                    break
                indexes.add(neighbor)
    snippet = []
    previous = None
    for index in sorted(indexes):
        if previous is not None and index > previous + 1:
            snippet.append(None)
        snippet.append(rows[index])
        previous = index
    return snippet


def hunk_location(hunk, annotation):
    return annotation.get("location") or hunk["hint"] or "变更片段"


def report_pairs(hunks, annotations, source_only, coverage, refresh):
    cards = {}
    for hunk in hunks:
        rows = hunk["rows"]
        positions = {row["id"]: index for index, row in enumerate(rows)}
        for explanation, block_rows in explained_blocks(rows, coverage):
            snippet = paired_snippet(rows, positions, block_rows, coverage.omitted)
            sections = cards.setdefault(explanation.anchor, (explanation, []))[1]
            sections.append((hunk, block_rows, snippet))

    pairs = []
    shown_context = set()
    for explanation, sections in cards.values():
        snippet, block_rows, locations, context = [], [], [], []
        for hunk, rows, section in sections:
            hunk_id = hunk["id"]
            annotation = annotations.get(hunk_id, {})
            location = hunk_location(hunk, annotation)
            locations.append(location)
            if len(sections) > 1:
                snippet.append(f'{location} · {hunk["header"]}' if hunk["header"] else location)
            snippet.extend(section)
            block_rows.extend(rows)
            if hunk_id not in shown_context:
                shown_context.add(hunk_id)
                detail = hunk_context(annotation)
                if detail:
                    heading = f'<strong>{prose(location)}</strong>' if len(sections) > 1 else ""
                    context.append(f'<div class="pair-context-section">{heading}{detail}</div>')
        code = diff_panel(diff_table(snippet, source_only, coverage, "paired"))
        links = explanation_links(block_rows, source_only)
        title = explanation.title or (locations[0] if len(set(locations)) == 1 else "")
        heading = f'<h4>{prose(title)}</h4>' if title else ""
        if len(sections) == 1 and locations[0] != title:
            heading += f'<div class="pair-location">{prose(locations[0])}</div>'
        paragraphs = "".join(
            f'<p>{prose(paragraph)}</p>'
            for paragraph in re.split(r"\r?\n[ \t]*\r?\n", explanation.text.strip()) if paragraph
        )
        badge = refresh_badge((row["id"] for row in block_rows), refresh)
        details = f'<details class="pair-context"><summary>依据与上下文</summary>{"".join(context)}</details>' if context else ""
        pairs.append(
            f'<article class="review-pair">{code}'
            f'<section class="pair-note" id="{explanation.anchor}" aria-label="变更说明">'
            f'{heading}<div class="explanation-label">{badge}{links}</div>'
            f'{paragraphs}{details}</section></article>'
        )
    return f'<div class="paired-file">{"".join(pairs)}</div>' if pairs else ""


def report_related(snippets):
    if not snippets:
        return ""
    figures = "".join(
        f'<figure><figcaption><strong>{prose(snippet["label"])}</strong>'
        f'<span class="related-source">{prose(snippet["source"])}</span></figcaption>'
        f'<pre><code>{escape(snippet["code"])}</code></pre></figure>'
        for snippet in snippets
    )
    return f'<details class="related-code"><summary>关联代码</summary>{figures}</details>'


def hunk_context(annotation):
    parts = []
    if annotation.get("overview", "").strip():
        parts.append(f'<p class="hunk-overview">{prose(annotation["overview"])}</p>')
    if annotation.get("evidence", "").strip():
        parts.append(f'<p class="hunk-evidence"><strong>依据</strong> {prose(annotation["evidence"])}</p>')
    parts.append(report_related(annotation.get("related", [])))
    return "".join(parts)


def omission_note(ids, omitted, unit):
    counts = Counter(omitted[identifier] for identifier in ids if identifier in omitted)
    if not counts:
        return ""
    categories = "、".join(
        f"{label} {counts[category]}" for category, label in OMISSION_LABELS.items() if counts[category]
    )
    return (
        f'<span class="omission-note">仅记录 {sum(counts.values())} {unit}'
        f'<span class="omission-categories">（{categories}）</span></span>'
    )


def report_hunk(hunk, annotation, source_only, coverage):
    rows = hunk["rows"]
    hunk_id = hunk["id"]
    note = omission_note((row["id"] for row in rows), coverage.omitted, "行")
    location = prose(hunk_location(hunk, annotation))
    span = f'<code class="hunk-range">{escape(hunk["header"])}</code>' if hunk["header"] else ""
    details = hunk_context(annotation)
    return (
        f'<section id="hunk-{hunk_id}" class="change-hunk">'
        f'<header class="hunk-heading"><h4 class="hunk-location">{location}</h4>{span} {note}</header>'
        f'{details}<div class="hunk-body">{report_diff(rows, source_only, coverage)}</div></section>'
    )


def report_file_hunks(hunks, annotations, coverage, view, refresh):
    rows = [row for hunk in hunks for row in hunk["rows"]]
    source_only = any(row["kind"] == "selected" for row in rows) and all(row["old"] is None for row in rows)
    complete = "".join(report_hunk(hunk, annotations.get(hunk["id"], {}), source_only, coverage) for hunk in hunks)
    pairs = report_pairs(hunks, annotations, source_only, coverage, refresh)
    if not pairs:
        return complete
    open_attr = " open" if view != "paired" else ""
    return (
        f'<div class="file-views">{pairs}<details class="file-diff"{open_attr}>'
        f'<summary>查看完整差异</summary>{complete}</details></div>'
    )


def report_events(events, coverage, refresh):
    if not events:
        return ""
    parts = ['<section class="file-events"><h4>文件事件</h4><ul>']
    for event in events:
        identifier = event["id"]
        description = f'<strong>{prose(event["detail"])}</strong>'
        explanation = coverage.explained.get(identifier)
        anchor = explanation.anchor if explanation else f"event-{identifier}"
        if explanation:
            description += f' {refresh_badge((identifier,), refresh)}<p>{prose(explanation.text)}</p>'
        else:
            category = OMISSION_LABELS[coverage.omitted[identifier]]
            description += f' <span class="omission-note">仅记录 · {category}</span>'
        parts.append(f'<li id="{anchor}" class="file-event">{description}</li>')
    parts.append("</ul></section>")
    return "".join(parts)


def report_content(groups, annotations, coverage, snapshot_index, view, refresh):
    content = []
    for index, group in enumerate(groups, start=1):
        label = escape(group["label"] or f"变更组 {index}")
        content += [
            f'<section id="group-{index}" class="change-group">',
            f'<header class="group-heading"><h2>{label}</h2>{group_refs(group)}</header>',
        ]
        for file in group["files"]:
            identifier = file["id"]
            items = snapshot_index.files[identifier]
            collapsed = bool(items) and all(item in coverage.omitted for item in items)
            if collapsed:
                note = omission_note(items, coverage.omitted, "项")
                content += [
                    f'<details id="file-{identifier}" class="change-file omitted-file">',
                    f'<summary class="file-heading"><span class="file-title">{file_title(file)}</span> {note}</summary>',
                ]
            else:
                content += [
                    f'<section id="file-{identifier}" class="change-file">',
                    f'<header class="file-heading"><h3>{file_title(file)}</h3></header>',
                ]
            content.append(report_events(file["events"], coverage, refresh))
            content.append(report_file_hunks(file["hunks"], annotations, coverage, view, refresh))
            content.append("</details>" if collapsed else "</section>")
        if not group["files"]:
            content.append('<p class="empty-state">此变更组没有文件变更。</p>')
        content.append("</section>")
    if not content:
        return '<p class="empty-state">所选范围没有可解释的变更。</p>'
    return "\n".join(content)


def render(snapshot, analysis, view, coverage, index, keep_line_details=False, state=""):
    groups = snapshot["groups"]
    if not keep_line_details:
        coverage = merge_adjacent_line_explanations(groups, coverage)
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    return template.substitute(
        title=escape(analysis["title"]),
        summary=prose(analysis["summary"]),
        scope=prose(snapshot["scope"]),
        view=escape(view),
        stats=report_stats(groups, coverage),
        notes=report_notes(snapshot["notes"]),
        topics=report_topics(groups, analysis, coverage, index),
        toc=report_toc(groups),
        content=report_content(groups, analysis.get("hunks", {}), coverage, index, view, analysis.get("refresh", {})),
        state=state,
    )


def write_report(path, html):
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(html)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("analysis", type=Path, nargs="?")
    parser.add_argument("--outline", action="store_true")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--view", choices=VIEWS, default="paired")
    parser.add_argument("--keep-line-details", action="store_true", help="保留分析中已拆成单行的说明")
    parser.add_argument("--repo", type=Path, default=Path("."), help="用来核对报告所引用依赖的仓库或工作区")
    parser.add_argument("--no-refresh-state", action="store_true", help="生成不包含刷新数据的 HTML")
    args = parser.parse_args()
    if args.outline and (args.analysis is not None or args.output is not None):
        parser.error("--outline 只接收快照，并将 JSON 输出到标准输出")
    if not args.outline and (args.analysis is None or args.output is None):
        parser.error("生成报告需要提供分析 JSON 和 -o 输出路径")

    try:
        snapshot = read_json(args.snapshot)
        index = validate_snapshot(snapshot)
        if args.outline:
            print(json.dumps(outline(index), ensure_ascii=False, indent=2))
            return 0
        if args.output.resolve() in {path.resolve() for path in (args.snapshot, args.analysis, TEMPLATE)}:
            raise ValueError("输出路径必须与快照、分析和模板路径不同")
        analysis = read_json(args.analysis)
        coverage = validate_analysis(analysis, index)
        state = "" if args.no_refresh_state else report_state(snapshot, analysis, args.repo)
        html = render(snapshot, analysis, args.view, coverage, index, keep_line_details=args.keep_line_details, state=state)
        write_report(args.output, html)
    except (OSError, ValueError) as exc:
        print(f"render.py: {exc}", file=sys.stderr)
        return 1
    print(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
