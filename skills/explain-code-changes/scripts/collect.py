#!/usr/bin/env python3
"""Collect Git changes or a unified patch for an explanation report."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


from report_state import workspace_id, workspace_root

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
PATCH_OPTIONS = (
    "--no-color", "--no-ext-diff", "--no-textconv", "--no-relative",
    "--src-prefix=a/", "--dst-prefix=b/", "--output-indicator-new=+",
    "--output-indicator-old=-", "--output-indicator-context= ", "--unified=3",
    "--inter-hunk-context=0", "--find-renames", "--submodule=short",
    "--ignore-submodules=none",
)
UNMERGED_FILTER = "--diff-filter=ACDMRTXB"


class CollectError(Exception):
    pass


def decode(data):
    # Show undecodable bytes explicitly and keep the JSON writable as UTF-8.
    return data.decode("utf-8", "backslashreplace")


def lf_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def git(repo, *args, allowed=(0,)):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    result = subprocess.run(
        ["git", "--no-pager", "--literal-pathspecs", "-c", "core.quotePath=false",
         "-C", os.fspath(repo), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False,
    )
    if result.returncode not in allowed:
        message = decode(result.stderr).strip()
        raise CollectError(message or f"Git 命令失败，退出码 {result.returncode}")
    return result.stdout


def repo_root(directory):
    root = git(directory, "rev-parse", "--show-toplevel").removesuffix(b"\n")
    return Path(os.fsdecode(root))


def resolve_commit(repo, rev):
    return decode(git(repo, "rev-parse", "--verify", "--end-of-options",
                      f"{rev}^{{commit}}")).strip()


def file_record(old_path=None, new_path=None):
    return {"old_path": old_path, "new_path": new_path, "events": [], "hunks": []}


def describe(file, detail):
    file["events"].append({"detail": detail})


def group(label, old_ref, new_ref, files):
    return {"label": label, "old_ref": old_ref, "new_ref": new_ref, "files": files}


def git_unquote(path):
    if not (path.startswith('"') and path.endswith('"')):
        return path
    out = bytearray()
    raw = path[1:-1]
    escapes = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13,
               '"': 34, "\\": 92}
    i = 0
    while i < len(raw):
        char = raw[i]
        i += 1
        if char != "\\" or i == len(raw):
            out.extend(char.encode("utf-8"))
            continue
        octal = raw[i:i + 3]
        if re.fullmatch(r"[0-3][0-7]{2}", octal):
            out.append(int(octal, 8))
            i += 3
        else:
            if raw[i] in escapes:
                out.append(escapes[raw[i]])
            else:
                out.extend(("\\" + raw[i]).encode("utf-8"))
            i += 1
    return decode(bytes(out))


def unprefix(path, prefix):
    path = git_unquote(path)
    if path == "/dev/null":
        return None
    return path.removeprefix(prefix)


def marker_path(marker, prefix):
    path = marker.split("\t", 1)[0].strip("\r")
    return unprefix(path, prefix)


def git_header_paths(header):
    """Handle quotes and spaces, preferring identical paths when ambiguous."""
    pair = header.removeprefix("diff --git ")
    starts = [m.start() for m in re.finditer(r' (?="?(?:b/|/dev/null))', pair)]
    choices = [(unprefix(pair[:start], "a/"), unprefix(pair[start + 1:], "b/"))
               for start in starts]
    for left, right in choices:
        if left == right:
            return left, right
    return choices[0] if choices else (None, None)


def read_hunk(lines, start):
    header = lines[start].removesuffix("\r")
    match = HUNK.fullmatch(header)
    if match is None:
        raise CollectError(f"第 {start + 1} 行的 diff 块标题无效：{header}")
    old_line, old_count, new_line, new_count, hint = match.groups()
    old_line, new_line = int(old_line), int(new_line)
    old_left, new_left = int(old_count or 1), int(new_count or 1)
    rows = []
    i = start + 1
    while i < len(lines):
        line = lines[i]
        if line.removesuffix("\r") == r"\ No newline at end of file":
            if not rows:
                raise CollectError(f"第 {i + 1} 行的末尾换行标记没有对应代码行")
            rows[-1]["note"] = "此版本的文件末尾没有换行符"
            i += 1
            continue
        if old_left == 0 and new_left == 0:
            break
        marker, code = line[:1], line[1:]
        if marker == " " and old_left > 0 and new_left > 0:
            rows.append({"kind": "context", "old": old_line, "new": new_line, "text": code})
            old_line += 1
            new_line += 1
            old_left -= 1
            new_left -= 1
        elif marker == "-" and old_left > 0:
            rows.append({"kind": "delete", "old": old_line, "new": None, "text": code})
            old_line += 1
            old_left -= 1
        elif marker == "+" and new_left > 0:
            rows.append({"kind": "add", "old": None, "new": new_line, "text": code})
            new_line += 1
            new_left -= 1
        else:
            raise CollectError(f"第 {i + 1} 行与 diff 块声明的行数不一致：{header}")
        i += 1
    if old_left or new_left:
        raise CollectError(f"diff 块缺少代码行：{header}")
    return {"hint": hint.strip(), "header": header, "rows": rows}, i


def read_raw(data):
    raw, sep, patch = data.partition(b"\0\0")
    if not sep:
        raise CollectError("Git 没有返回可辨识的变更清单及补丁")
    tokens = raw.split(b"\0")
    files = []
    i = 0
    while i < len(tokens):
        fields = tokens[i].split()
        if len(fields) != 5 or not fields[0].startswith(b":") or i + 1 >= len(tokens):
            raise CollectError("Git 返回了无法辨识的文件变更记录")
        old_mode, new_mode, _, _, status = fields
        code = status[:1]
        path = decode(tokens[i + 1])
        i += 2
        old = None if code == b"A" else path
        new = None if code == b"D" else path
        if code in (b"R", b"C"):
            if i >= len(tokens):
                raise CollectError("Git 的重命名或复制记录缺少目标文件")
            new = decode(tokens[i])
            i += 1
        file = file_record(old, new)
        if code == b"T":
            file["_type_change"] = True
        if code == b"R":
            describe(file, f"文件路径从 {old} 改为 {new}")
        if code == b"C":
            describe(file, f"文件由 {old} 复制到 {new}")
        old_mode = old_mode.removeprefix(b":")
        if old_mode != new_mode and b"000000" not in (old_mode, new_mode):
            describe(file, f"文件模式从 {decode(old_mode)} 改为 {decode(new_mode)}")
        if b"160000" in (old_mode, new_mode):
            describe(file, "子模块引用或工作区状态发生变化")
        if b"120000" in (old_mode, new_mode):
            describe(file, "符号链接目标或文件类型发生变化")
        files.append(file)
    return files, patch


def fallback_event(file):
    if file["events"] or file["hunks"]:
        return
    if file["old_path"] is None and file["new_path"] is not None:
        describe(file, "新增文件，补丁没有文本行")
    elif file["new_path"] is None and file["old_path"] is not None:
        describe(file, "删除文件，补丁没有文本行")
    else:
        describe(file, "文件有变更记录，补丁没有文本行")


def read_patch(data, sources=None):
    """Read Git or ordinary unified patches, including JetBrains Index headers."""
    lines = lf_lines(decode(data.removeprefix(b"\xef\xbb\xbf")))
    files = []
    active = None
    path_markers = False
    index_header = False
    git_header = None
    joined_type_change = False
    git_paths = False
    binary_payload = False
    old_mode = None
    i = 0

    def begin(old=None, new=None):
        if sources is None:
            file = file_record(old, new)
        else:
            if len(files) == len(sources):
                raise CollectError("Git 的文件记录数少于补丁文件数")
            file = sources[len(files)]
        files.append(file)
        return file

    while i < len(lines):
        line = lines[i].removesuffix("\r")
        start_pair = line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ ")
        if line.startswith(("diff --cc ", "diff --combined ", "@@@")):
            raise CollectError("无法展开 combined diff；请改用单父版本对比或普通 unified diff")
        if line.startswith("diff --git "):
            joined_type_change = bool(
                active is not None and git_header == line
                and (active.get("_type_change") or active["new_path"] is None)
                and i + 1 < len(lines) and lines[i + 1].startswith("new file mode ")
            )
            if not index_header and not joined_type_change:
                active = begin(*git_header_paths(line))
            if joined_type_change and sources is None:
                describe(active, "同一路径的文件类型发生变化")
            path_markers, git_paths, binary_payload, old_mode = False, True, False, None
            index_header, git_header = False, line
        elif line.startswith("Index: "):
            path = line.removeprefix("Index: ")
            active = begin(path, path)
            path_markers, git_paths, binary_payload, old_mode = False, False, False, None
            index_header, git_header, joined_type_change = True, None, False
        elif start_pair and not binary_payload:
            if active is None or path_markers or (active["hunks"] and not joined_type_change):
                active = begin()
                path_markers, git_paths, old_mode = False, False, None
                joined_type_change = False
            if sources is None:
                left = line[4:]
                right = lines[i + 1][4:].removesuffix("\r")
                old_text, new_text = git_unquote(left.split("\t", 1)[0]), git_unquote(right.split("\t", 1)[0])
                pair_has_prefixes = not active["old_path"] and not active["new_path"] and (
                    (old_text.startswith("a/") and new_text.startswith("b/"))
                    or (old_text == "/dev/null" and new_text.startswith("b/"))
                    or (old_text.startswith("a/") and new_text == "/dev/null")
                )
                use_prefix = git_paths or pair_has_prefixes
                if not joined_type_change:
                    active["old_path"] = marker_path(left, "a/" if use_prefix else "")
                active["new_path"] = marker_path(right, "b/" if use_prefix else "")
            path_markers = True
            index_header = False
            i += 1
        elif line.startswith("@@"):
            if active is None:
                raise CollectError(f"第 {i + 1} 行的 diff 块没有文件标题")
            hunk, i = read_hunk(lines, i)
            active["hunks"].append(hunk)
            continue
        elif active is not None:
            if line.startswith(("Binary files ", "GIT binary patch", "Cannot display: file marked as a binary type")):
                describe(active, "二进制文件发生变化，补丁没有可逐行解释的文本")
                binary_payload |= line.startswith("GIT binary patch")
            elif line.startswith(("rename from ", "copy from ")):
                if sources is None:
                    active["old_path"] = git_unquote(line.split(" from ", 1)[1])
            elif line.startswith(("rename to ", "copy to ")):
                if sources is None:
                    active["new_path"] = git_unquote(line.split(" to ", 1)[1])
                    verb = "从以下路径重命名" if line.startswith("rename to ") else "从以下路径复制"
                    describe(active, f"{verb}：{active['old_path']} → {active['new_path']}")
            elif line.startswith("old mode "):
                old_mode = line.removeprefix("old mode ")
            elif line.startswith("new mode ") and sources is None:
                describe(active, f"文件模式从 {old_mode or '未知'} 改为 {line.removeprefix('new mode ')}")
            elif line.startswith("new file mode ") and sources is None and not joined_type_change:
                active["old_path"] = None
            elif line.startswith("deleted file mode ") and sources is None:
                active["new_path"] = None
            elif (active["hunks"] and not binary_payload and line.startswith(("+", "-"))
                    and line not in ("-- ",) and not line.startswith("--- ")):
                raise CollectError(f"第 {i + 1} 行位于 diff 块声明的范围之外")
        i += 1
    if sources is not None and len(files) != len(sources):
        raise CollectError("Git 的文件记录数与补丁文件数不一致")
    if data.strip() and not files:
        raise CollectError("输入没有可识别的文件标题；请使用 unified diff")
    for file in files:
        file.pop("_type_change", None)
        fallback_event(file)
    return files


def git_patch(repo, command, arguments, paths):
    data = git(repo, command, "--raw", "-z", "--patch", *PATCH_OPTIONS,
               *arguments, "--", *paths)
    if not data:
        return []
    files, patch = read_raw(data)
    return read_patch(patch, files)


def unmerged_groups(repo, paths):
    stages = {}
    data = git(repo, "ls-files", "--unmerged", "-z", "--", *paths)
    for entry in data.split(b"\0")[:-1]:
        metadata, sep, path = entry.partition(b"\t")
        fields = metadata.split()
        if not sep or len(fields) != 3 or fields[2] not in (b"1", b"2", b"3"):
            raise CollectError("Git 返回了无法辨识的冲突路径")
        stages.setdefault(path, set()).add(int(fields[2]))
    baselines = {
        1: ("--base", "索引阶段 1（共同版本）"),
        2: ("--ours", "索引阶段 2（ours 版本）"),
        3: ("--theirs", "索引阶段 3（theirs 版本）"),
    }
    files_by_stage = {}
    for path, options in stages.items():
        stage = min(options)
        flag, description = baselines[stage]
        files = git_patch(repo, "diff", (flag, UNMERGED_FILTER), [os.fsdecode(path)])
        if not files:
            name = decode(path)
            files = [file_record(name, name)]
        for file in files:
            describe(file, f"此文件仍有未解决的合并冲突。旧侧为{description}，新侧为当前工作区")
        files_by_stage.setdefault(stage, []).extend(files)
    return [
        group(f"未解决的合并冲突 · {baselines[stage][1]}", f"INDEX_STAGE_{stage}",
              "WORKTREE", files)
        for stage, files in files_by_stage.items()
    ]


def untracked_files(repo, paths):
    data = git(repo, "ls-files", "--others", "--exclude-standard", "-z", "--", *paths)
    files = []
    for entry in data.split(b"\0")[:-1]:
        name = decode(entry)
        path = os.fsdecode(entry)
        source = repo / path
        if not source.is_symlink() and not source.is_file():
            file = file_record(None, name)
            describe(file, "未跟踪的目录、嵌套仓库或特殊文件，补丁没有可逐行解释的文本")
            files.append(file)
            continue
        patch = git(repo, "diff", "--no-index", *PATCH_OPTIONS, "--", os.devnull, path,
                    allowed=(0, 1))
        file = file_record(None, name)
        if source.is_symlink():
            describe(file, "新增符号链接")
        files.extend(read_patch(patch, [file]) if patch else [file])
        fallback_event(file)
    return files


def worktree(repo, paths):
    try:
        head = resolve_commit(repo, "HEAD")
    except CollectError:
        candidates = git(repo, "rev-parse", "--verify", "HEAD", allowed=(0, 128))
        if candidates:
            raise
        head = "EMPTY"
    staged = git_patch(repo, "diff", ("--cached", "--ita-invisible-in-index", UNMERGED_FILTER), paths)
    unstaged = git_patch(repo, "diff", ("-0", "--ita-invisible-in-index", UNMERGED_FILTER), paths)
    untracked = untracked_files(repo, paths)
    return [
        group("已暂存", head, "INDEX", staged),
        group("未暂存", "INDEX", "WORKTREE", unstaged),
        group("未跟踪", "EMPTY", "WORKTREE", untracked),
        *unmerged_groups(repo, paths),
    ]


def commits(repo, revisions, parent, paths):
    if parent < 1:
        raise CollectError("--parent 必须为正整数")
    groups = []
    seen = set()
    for revision in revisions:
        target = resolve_commit(repo, revision)
        if target in seen:
            continue
        seen.add(target)
        headers = git(repo, "cat-file", "commit", target).partition(b"\n\n")[0]
        parents = [decode(line[7:]) for line in headers.split(b"\n") if line.startswith(b"parent ")]
        if not parents and parent == 1:
            files = git_patch(repo, "diff-tree", ("--root", "--no-commit-id", "-r", target), paths)
            base = "EMPTY"
        else:
            if parent > len(parents):
                raise CollectError(f"提交 {revision} 没有第 {parent} 个父提交")
            base = parents[parent - 1]
            files = git_patch(repo, "diff", (base, target), paths)
        groups.append(group(f"提交 {revision} ({target[:12]})", base, target, files))
    return groups


def compare(repo, old, new, paths):
    base, target = resolve_commit(repo, old), resolve_commit(repo, new)
    files = git_patch(repo, "diff", (base, target), paths)
    return [group(f"{old} → {new}", base, target, files)]


def patches(inputs):
    groups = []
    stdin_used = False
    for path in inputs:
        if path == "-":
            if stdin_used:
                raise CollectError("只能读取一次标准输入")
            data = sys.stdin.buffer.read()
            label = "标准输入补丁"
            stdin_used = True
        else:
            file = Path(path)
            data = file.read_bytes()
            label = file.name
        record = group(label, "PATCH_BASE", "PATCH_RESULT", read_patch(data))
        if path != "-":
            record["source"] = workspace_id(file)
        groups.append(record)
    return groups


def selected_lines(repo, path, start, end, ref):
    source = Path(path)
    if ref:
        pinned = resolve_commit(repo, ref)
        if source.is_absolute():
            source = source.relative_to(repo)
        candidate = source.as_posix()
        if ".." in source.parts:
            raise CollectError("历史版本的文件路径必须在 Git 仓库内")
        data = git(repo, "cat-file", "blob", f"{pinned}:{candidate}")
        name = candidate
    else:
        pinned = "WORKTREE"
        source = repo / source
        data = source.read_bytes()
        name = os.path.relpath(source, repo)
    if b"\0" in data:
        raise CollectError("指定文件含二进制内容，无法按文本行解释")
    lines = lf_lines(decode(data))
    if not 1 <= start <= end <= len(lines):
        raise CollectError(f"行范围须满足 1 ≤ START ≤ END ≤ {len(lines)}")
    rows = []
    for number in range(max(1, start - 3), min(len(lines), end + 3) + 1):
        kind = "selected" if start <= number <= end else "context"
        row = {"kind": kind, "old": None, "new": number, "text": lines[number - 1]}
        if number == len(lines) and not data.endswith(b"\n"):
            row["note"] = "此版本的文件末尾没有换行符"
        rows.append(row)
    file = file_record(name, name)
    file["hunks"].append({"hint": "", "header": f"第 {start}–{end} 行", "rows": rows})
    return [group(f"{name} · 第 {start}–{end} 行", pinned, pinned, [file])]


def assign_ids(groups):
    number = 0
    for item in groups:
        for file in item["files"]:
            number += 1
            file_id = f"f{number}"
            file["id"] = file_id
            for i, event in enumerate(file["events"], 1):
                event["id"] = f"{file_id}-e{i}"
            for i, hunk in enumerate(file["hunks"], 1):
                hunk_id = f"{file_id}-h{i}"
                hunk["id"] = hunk_id
                for j, row in enumerate(hunk["rows"], 1):
                    row["id"] = f"{hunk_id}-r{j}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Git 仓库或其子目录，默认当前目录")
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("worktree", "commits", "compare"):
        command = sub.add_parser(mode)
        command.add_argument("--path", action="append", default=[], help="仓库相对路径，可重复")
        if mode == "commits":
            command.add_argument("revisions", nargs="+")
            command.add_argument("--parent", type=int, default=1)
        if mode == "compare":
            command.add_argument("old")
            command.add_argument("new")
    patch = sub.add_parser("patch")
    patch.add_argument("inputs", nargs="+")
    lines = sub.add_parser("lines")
    lines.add_argument("file")
    lines.add_argument("start", type=int)
    lines.add_argument("end", type=int)
    lines.add_argument("--ref")
    args = parser.parse_args()

    try:
        notes = []
        if args.mode == "patch":
            repo = workspace_root(args.repo)
            groups = patches(args.inputs)
            scope = "指定补丁或变更列表"
        elif args.mode == "lines":
            repo = Path(args.repo).resolve()
            if args.ref:
                repo = repo_root(repo)
            else:
                try:
                    repo = repo_root(repo)
                except CollectError:
                    pass
            groups = selected_lines(repo, args.file, args.start, args.end, args.ref)
            scope = "指定源码行"
        else:
            repo = repo_root(args.repo)
            if args.mode == "worktree":
                groups = worktree(repo, args.path)
                scope = "当前未提交的变更"
            elif args.mode == "commits":
                groups = commits(repo, args.revisions, args.parent, args.path)
                scope = "指定提交"
            else:
                groups = compare(repo, args.old, args.new, args.path)
                scope = "指定版本对比"
        if args.mode == "worktree":
            groups = [item for item in groups if item["files"]]
        if not any(item["files"] for item in groups):
            notes.append("所选范围内没有变更")
        assign_ids(groups)
        origin = {"workspace": workspace_id(repo), "mode": args.mode}
        json.dump({"scope": scope, "groups": groups, "notes": notes, "origin": origin},
                  sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    except (CollectError, OSError, ValueError) as error:
        parser.exit(1, f"collect.py: {error}\n")


if __name__ == "__main__":
    main()
