# Explain Code Changes

一个可在支持 Agent Skills 的客户端中使用的代码解释 Skill。按逻辑块讲清关键改动的原因和实际影响，生成带文件、方法、旧新行号及附近代码的离线 HTML。

[一页式使用指南](https://mqguer.github.io/explain-code-changes/) · [试读示例报告](https://mqguer.github.io/explain-code-changes/example.html) · [npm 安装包](https://www.npmjs.com/package/@gagerain/explain-code-changes)

## 安装

通过 npm 安装需要 Node.js 18 或更新版本。默认安装到 `~/.agents/skills/explain-code-changes`。

```sh
npx --yes --registry=https://registry.npmjs.org @gagerain/explain-code-changes install
```

需要装进指定客户端的目录时，选择对应的 `--agent`，或用 `--skills-dir` 给出该客户端的 Skill 目录。

```sh
npx --yes @gagerain/explain-code-changes install --agent claude-code
npx --yes @gagerain/explain-code-changes install --agent codex
npx --yes @gagerain/explain-code-changes install --agent cursor
npx --yes @gagerain/explain-code-changes install --skills-dir /path/to/skills
```

升级时在原来的安装命令末尾加 `--update`，安装器会备份旧版本。已有 Codex 安装命令中的 `--codex-home DIR` 仍可使用。

也可以下载或克隆 GitHub 仓库，将完整的 [`skills/explain-code-changes`](skills/explain-code-changes) 目录复制到客户端的 Skill 目录。运行时需要支持 Agent Skills 的客户端和 Python 3.9 或更新版本。从 Git 仓库取变更时需要 Git。

## 调用

在目标项目的对话中描述要解释的范围和细致程度。客户端支持 Skill 选择器时，也可先选中 `explain-code-changes`。

> 用 explain-code-changes 解释当前所有未提交改动。按逻辑块讲清行为变化，生成代码与说明并排的 HTML。

| 范围 | 输入示例 |
| --- | --- |
| 未提交改动 | 解释当前所有未提交变更，包括暂存、未暂存与未跟踪文件。 |
| IDE ChangeList | 分别解释 `重试调整.patch` 和 `文案调整.patch` 两份导出补丁。 |
| 选定提交 | 逐次解释 `a1b2c3d` 和 `e4f5a6b`。 |
| 用户指定 | 解释 `src/parser.py` 第 12 到 35 行，或比较其在两个版本间的变化。 |

报告默认按逻辑块解释运行行为、关键条件、数据变化和异常路径，有证据时标明依据，推测出的动机也会标明。常规导入、服务装配、例行测试和文档改动可以合并或折叠，报告仍列出这些改动，展开即可核对完整差异。需要更细时，可以要求展开某一块，或逐行解释指定范围。

报告开头按行为列出关键变化，点击即可跳到代码。一个主题可以把多个文件的作用串起来，例如从请求入口跳到实际决定结果的业务规则。正文仍按逻辑块把代码和说明并排展示，完整差异按文件展开。窄屏下代码与说明上下排列。

继续修改后，可以对 Agent 说「按同一范围刷新上一次报告」。保留上一份 HTML 即可使用增量刷新。新报告标出本次新增、更新和沿用的说明。实现和命令见 [报告格式](skills/explain-code-changes/references/report.md#刷新已有报告)。

## 许可证

[MIT](LICENSE)
