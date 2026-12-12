# Explain Code Changes

把一次代码变更交给 Codex，得到逐行讲解的离线 HTML。每个片段都有文件、方法、前后行号和附近代码，可以点击改动行查看写法背后的原因。

[一页式使用指南](https://mqguer.github.io/explain-code-changes/) · [试读示例报告](https://mqguer.github.io/explain-code-changes/example.html) · [npm 安装包](https://www.npmjs.com/package/@gagerain/explain-code-changes)

## 安装

通过 npm 安装需要 Node.js 18 或更新版本。

```sh
npx --yes --registry=https://registry.npmjs.org @gagerain/explain-code-changes install
```

也可以从 GitHub 获取源码，再用同一个安装命令入口安装。

```sh
git clone --depth 1 https://github.com/MQguer/explain-code-changes.git
node explain-code-changes/bin/explain-code-changes.cjs install
```

安装位置是 `$CODEX_HOME/skills/explain-code-changes`。未设置 `CODEX_HOME` 时使用 `~/.codex/skills/explain-code-changes`。手动安装可把完整的 `skill/` 目录复制到该位置。使用 `~/.agents/skills` 的 Codex 环境，可以给安装命令加 `--codex-home "$HOME/.agents"`。运行 Skill 需要 Codex、Git 和 Python 3.9 或更新版本。

## 在 Codex 中调用

打开目标项目，在新对话中输入：

> 用 `$explain-code-changes` 逐行解释当前所有未提交改动，生成 HTML，默认使用阅读优先视图。

| 范围 | 输入示例 |
| --- | --- |
| 未提交改动 | 解释当前所有未提交变更，包括暂存、未暂存与未跟踪文件。 |
| IDE ChangeList | 分别解释 `重试调整.patch` 和 `文案调整.patch` 两份导出补丁。 |
| 选定提交 | 逐次解释 `a1b2c3d` 和 `e4f5a6b`。 |
| 用户指定 | 解释 `src/parser.py` 第 12 到 35 行，或比较其在两个版本间的变化。 |

HTML 内置并排对照、统一差异和阅读优先三种视图。生成前校验每个新增或删除行是否有说明，注释、空行、标点也包含在内。能回查的原因会注明依据，推测会标明。

## 许可证

[MIT](LICENSE)
