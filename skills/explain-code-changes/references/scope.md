# 变更范围与取数

以下示例的 `$skill_dir` 指实际 Skill 目录，`$repo` 指目标 Git 仓库或其工作区。把快照保存在目标工作区外的临时目录，避免它进入未跟踪文件清单。脚本使用 Python 3.9 或更新版本的标准库和本地 Git。

## 当前未提交

```sh
python3 "$skill_dir/scripts/collect.py" --repo "$repo" worktree > "$job_dir/snapshot.json"
```

暂存是 HEAD→索引，未暂存是索引→工作区，未跟踪文件按新增展示。这样能保留同一行先暂存、后在工作区撤销的两次变化。合并冲突单列，按可用的索引阶段对比工作区并显示基线。默认遵守 Git 的忽略规则。路径过滤用重复的 `--path`，按仓库根目录相对路径选择文件或目录。检查快照的 `notes` 和文件事件，遇到子模块时按用户范围决定是否在子模块仓库另取快照。

## ChangeList

优先从 IDE 或变更管理工具取得指定列表精确的补丁。以 IntelliJ IDEA 为例，在 Commit 工具窗口选定列表，使用 **Create Patch from Local Changes**，核对选择项和路径基准。一个文件可按代码片段分属不同列表。用每个列表的实际名称保存补丁，多个补丁会依次生成独立变更组。 [部分提交与 ChangeList](https://www.jetbrains.com/help/idea/commit-and-push-changes.html) · [导出补丁](https://www.jetbrains.com/help/idea/using-patches.html)

```sh
python3 "$skill_dir/scripts/collect.py" --repo "$repo" patch "$job_dir/列表一.patch" "$job_dir/列表二.patch" > "$job_dir/snapshot.json"
```

若已有可信的 IDE 集成或明确的片段清单，可以用它导出补丁或限定准确的片段。只有列表名且无法读取归属时，向用户要导出的补丁。用户明确按整文件选择时才用 `worktree --path`。补丁模式接收 Git 或普通 unified diff，支持用 `-` 从标准输入读取一份补丁。合并提交的 combined diff 改用单父版本对比。从仓库读取额外上下文前，先核对相关版本和补丁行是否一致。证据不足时，使用补丁自带上下文并写明定位的限度。

## 提交

```sh
python3 "$skill_dir/scripts/collect.py" --repo "$repo" commits 953c720 feature~2 feature > "$job_dir/snapshot.json"
```

显式列出的提交按用户给定顺序解释。连续提交区间如 `base..tip`，先用 `git rev-list --reverse --topo-order base..tip` 枚举，再逐个传入哈希。合并提交默认相对第一父提交，用户另选时用 `--parent N`。根提交相对空树。用户要看某一阶段的累计净变化时，用 `compare` 比较两个明确版本。

## 用户指定

```sh
python3 "$skill_dir/scripts/collect.py" --repo "$repo" worktree --path src/parser.py
python3 "$skill_dir/scripts/collect.py" --repo "$repo" compare RELEASE_A RELEASE_B --path src/parser.py
python3 "$skill_dir/scripts/collect.py" --repo "$repo" lines src/parser.py 12 35 --ref RELEASE_B
```

每次调用把标准输出重定向到快照文件。`lines` 的行号从 1 开始，包含两端，省略 `--ref` 时读工作区。用户提供补丁、指定 hunk 或单条修改时，保持其准确边界。筛 hunk 或行时保留正确的旧新坐标，按实际入选范围重新生成补丁，避免用路径过滤误纳入同文件的其他改动。若用户给出前后两份代码，先本地保存，生成普通 unified diff 并以 `patch` 读取，`git diff --no-index` 返回 1 代表有差异。将报告里的位置和路径标为用户给定名称。

刷新上一份报告时，继续使用原来的仓库、范围和取数方式。用补丁文件取数时，可在同一位置保存新补丁，再按 [刷新流程](report.md#刷新已有报告) 生成草稿。

## 按版本定位上下文

- 提交、比较等用相应提交的旧路径和新路径查看同一版本的定义、调用处与测试，例如 `git show <commit>:<path>`。
- 暂存内容可用 `git show :<path>` 查看索引，未暂存新版来自工作区。历史版本、删除片段和改名前的代码从其旧快照读取。
- 路径、行号、方法签名或上下文找不到时，记录可以确认的粒度。增加关联引用时给读者足够的位置与版本信息。
