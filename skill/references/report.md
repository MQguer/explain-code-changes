# HTML 报告与覆盖校验

## 生成

先让脚本按快照生成需要填写的字段。解释只编辑 JSON，代码、文件、行号和增删状态取自原始快照。

```sh
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" --outline > "$job_dir/analysis.json"
python3 "$skill_dir/scripts/render.py" "$job_dir/snapshot.json" "$job_dir/analysis.json" \
  -o "$report_path" --view split
```

`analysis.json` 包含以下内容。

- `title` 是报告标题，`summary` 用短段落概括改动目的和关键影响。
- `hunks` 以片段 ID 为键。每项填 `location`（如 `OrderService.submit`、模块级导入、配置项、文档小节）、`overview`，有对应证据时可加 `evidence`。需要关联片段时可加 `related`，每项提供 `label`、`source`（文件、版本、行号）和 `code`。
- `explanations` 以行或文件事件的 ID 为键。每项写一段可独立理解的解释。旧行与新行各有 ID。普通上下文行无需填写。两侧行中重复出现的文件末尾标记、纯空白和其他细节，需要在对应说明中解释。

```json
{
  "title": "订单重试变量的命名调整",
  "summary": "明确计数记录的是已用次数。重试上限和运行逻辑保持原样。",
  "hunks": {
    "f1-h1": {
      "location": "OrderService.retry",
      "overview": "在初始化和重试判断中统一变量名。",
      "evidence": "同一方法中的递增和比较逻辑保持一致。",
      "related": []
    }
  },
  "explanations": {
    "f1-h1-r2": "旧名 attempts 没说清是已用次数还是重试上限。",
    "f1-h1-r3": "attempts_used 明确表示已用次数，仍从 0 开始计数。"
  }
}
```

渲染器将检查应有的片段、行和事件是否恰好各有一项说明，拒绝漏项、空说明、未知项和重复 JSON 键。再检查说明是否具体和准确、是否逐行讲清楚，推测的意图是否有依据。这一步依赖读代码所得的判断。

## 内置视图

| 参数 | 界面 | 使用场景 |
| --- | --- | --- |
| `split` | 旧版和新版并排，分别显示行号 | 在桌面上对照替换前后的代码 |
| `unified` | 单列显示旧新行号和 Git 补丁顺序 | 快速扫读或窄屏 |
| `reading` | 先展示片段与逐行说明，随后看代码 | 先理解写法，再回到代码 |

单个离线 HTML 包含三套视图。页面可由读者直接切换，使用相同的内容、目录、锚点和解释。修改版式时维护 `assets/report.html` 中的主题变量和布局；修改信息结构时同步更新渲染器。
