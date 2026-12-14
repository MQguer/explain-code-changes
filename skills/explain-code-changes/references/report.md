# HTML 报告与覆盖校验

生成模板骨架，填写分析，再渲染 HTML。示例中的 `$skill_dir` 是 Skill 目录，`$job_dir` 是包含快照的临时目录。

```sh
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" --outline > "$job_dir/analysis.json"
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" "$job_dir/analysis.json" \
  -o "$report_path" --repo "$repo" --view paired
```

## 分析结构

- `title` 和 `summary` 用来概括这次解释的主要改动或影响。
- `hunks` 以片段 ID 为键。有正文说明的片段需要填写 `location`，例如方法或配置项。可补充 `overview` 和 `evidence`，并用 `related` 引用相关代码。每条引用包含 `label`、`source`（文件、版本、行号）、`code`。
- `blocks` 是按逻辑组织的说明数组。`ids` 可包含同一文件记录下多个 diff 片段的行。用 `text` 讲清完整行为，可填简短的 `title`。保留每个参与片段的 `hunks` 定位。`depends_on` 列出判断用到的仓库相对文件路径，缺省表示依赖未知，`[]` 表示说明只依赖当前 diff 和快照里的上下文。
- `topics` 是首页导览，按重要程度排列。每项提供 `title`、`impact` 和 `links`。`impact` 写触发条件和旧新结果。`links` 可指向不同文件，每个链接包含已有正文说明的行或事件 `id`，以及表示该处作用的 `role`。例如为「缺少标签时显示引用键」分别链接「入口传入引用键」和「渲染时回退」。
- `explanations` 以单行或文件事件 ID 为键，适合文件事件或逐行分析。默认渲染只归并能识别的续写、直接使用的准备变量和同一目标的替换。`--keep-line-details` 可保留已有拆分。所有覆盖校验按原始行 ID 执行。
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
      "depends_on": [],
      "text": "把参数命名为已用次数，且仅在剩余额度大于零时允许重试。上限是 3 时，第 3 次投递后就停止。"
    }
  ],
  "explanations": {},
  "omissions": {
    "f1-h1-r2": "service-wiring",
    "f1-h1-r3": "service-wiring",
    "f2": "tests"
  },
  "topics": [
    {"title": "达到上限便停止重试", "impact": "已用次数达到 3 次时，旧条件允许再试，新条件直接停止。", "links": [{"id": "f1-h1-r4", "role": "查看重试条件"}]}
  ]
}
```

调整骨架时，从 `blocks[].ids` 中拿掉已归入省略范围的行。整段省略时删除该块及未填写的 `hunks` 占位项。普通上下文行保留在 diff 中。

## 校验与阅读

渲染器校验每条新增、删除、选中源码行和文件事件恰好被归入一次。未知 ID、重叠范围、漏项和空说明会阻止生成。报告分开统计解释、省略和总数。手工确认省略项确实无需单独讲解，块说明覆盖到关联的表达式和行为。

| 参数 | 界面 |
| --- | --- |
| `paired` | 「代码与说明」为默认视图。每段代码和解释并排显示，窄屏时上下排列，可展开完整差异 |
| `split` | 「新旧并排」分别显示旧版和新版的代码与行号 |
| `unified` | 「单栏对比」在同一栏按 Git 补丁顺序显示增删，保留旧新行号 |
| `reading` | 「先读说明」先列出每段解释，再展示文件的完整差异 |

单个 HTML 可随时切换视图。默认视图把分散的片段排进同一张代码表，保留方法和原行号。每个文件可展开完整差异。依据和相关代码在对应说明内展开。版式维护在 `assets/report.html`。

## 刷新已有报告

保留第一次生成的 HTML。按相同范围重新收集快照后，直接从旧 HTML 读取刷新数据。

```sh
python3 "$skill_dir/scripts/refresh.py" "$previous_report" "$job_dir/snapshot.json" \
  --repo "$repo" > "$job_dir/analysis.json"
```

填写留空的块和文件事件，复核更新过的主题及总览，再用上一节的渲染命令生成新报告。草稿里的 `refresh` 字段记录新增、更新和沿用，生成后会在导览和说明卡上标记。原报告可留作对比。

复用依赖相同的工作区和取数模式、可唯一对应的变更片段、完整覆盖的旧说明，以及有记录且仍一致的依赖。位于文件其他位置的逻辑会通过 `depends_on` 明确引用。改动了声明过的依赖，即使这一块 diff 没变也会留空重审。工作区、索引和固定提交的文件可核验。补丁无法验证跨版本文件时，外部依赖会重审。旧报告缺少内嵌数据时，用新版 Skill 收集一次快照和分析，生成一份可刷新的报告。需要分发不带刷新数据的 HTML 时，渲染加 `--no-refresh-state`。
