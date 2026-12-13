# HTML 报告与覆盖校验

生成模板骨架，填写分析，再渲染 HTML。示例中的 `$skill_dir` 是 Skill 目录，`$job_dir` 是包含快照的临时目录。

```sh
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" --outline > "$job_dir/analysis.json"
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" "$job_dir/analysis.json" \
  -o "$report_path" --view paired
```

## 分析结构

- `title` 和 `summary` 用来概括这次解释的主要改动或影响。
- `hunks` 以片段 ID 为键。有正文说明的片段需要填写 `location`，例如方法或配置项。可补充 `overview` 和 `evidence`，并用 `related` 引用相关代码。每条引用包含 `label`、`source`（文件、版本、行号）、`code`。
- `blocks` 是按逻辑组织的说明数组。`ids` 可包含同一文件记录下多个 diff 片段的行。用 `text` 讲清完整行为，可填简短的 `title`。例如把调用方和新增兜底方法一起解释，把结果不同的去重规则另列。保留每个参与片段的 `hunks` 定位。
- `explanations` 以单行或文件事件 ID 为键，适合文件事件或逐行分析。默认归并相邻的未命名单行说明，以及同一片段内相隔最多两行上下文或空白排版的明确续写，例如点式调用、SQL 谓词和参数续行。`--keep-line-details` 可保留已有拆分。所有覆盖校验按原始行 ID 执行。
- `omissions` 以文件、片段、单行或文件事件 ID 为键。类别可用 `imports`（常规导入）、`service-wiring`（服务引用或装配）、`tests`（测试）、`docs`（文档）、`formatting`（纯排版）。整文件或整片段省略时，用其上一级 ID 归类。

例如，一个片段同时修改了服务装配和重试条件，旁边还有一个测试文件。

```json
{
  "title": "投递重试的停止条件",
  "summary": "使用已用投递次数判断是否达到上限。",
  "hunks": {
    "f1-h1": {
      "location": "DeliveryQueue.can_retry",
      "evidence": "新增用例覆盖已用次数刚好达到上限的情况。"
    }
  },
  "blocks": [
    {
      "ids": ["f1-h1-r4", "f1-h1-r5", "f1-h1-r6", "f1-h1-r7"],
      "title": "次数用完便停止重试",
      "text": "把参数命名为已用次数，且仅在剩余额度大于零时允许重试。上限是 3 时，第 3 次投递后就停止。"
    }
  ],
  "explanations": {},
  "omissions": {
    "f1-h1-r2": "service-wiring",
    "f1-h1-r3": "service-wiring",
    "f2": "tests"
  }
}
```

调整骨架时，从 `blocks[].ids` 中拿掉已归入省略范围的行。整段省略时删除该块及未填写的 `hunks` 占位项。普通上下文行保留在 diff 中。

## 校验与阅读

渲染器校验每条新增、删除、选中源码行和文件事件恰好被归入一次。未知 ID、重叠范围、漏项和空说明会阻止生成。报告分开统计解释、省略和总数。手工确认省略项确实无需单独讲解，块说明覆盖到关联的表达式和行为。

| 参数 | 界面 |
| --- | --- |
| `paired` | 默认视图。按逻辑块并排展示代码和解释。窄屏时每块上下排列，完整差异可以展开 |
| `split` | 旧版和新版并排，分别显示行号 |
| `unified` | 单列保留旧新行号和 Git 补丁顺序 |
| `reading` | 先读代码块与说明，再看代码 |

单个 HTML 可随时切换视图。默认视图把分散的片段排进同一张代码表，保留方法和原行号。每个文件可展开完整差异。依据和相关代码在对应说明内展开。版式维护在 `assets/report.html`。
