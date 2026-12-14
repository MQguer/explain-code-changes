# 读懂代码改动

「读懂代码改动」是给 AI 编程助手用的技能（Agent Skill）。它把代码改动和通俗解释放进同一份 HTML 报告，帮你看懂**改了什么、为什么改、哪些情况下结果会变**。

提交前想检查 AI 刚写的代码，或想回看同事的某次提交，都可以让助手生成报告。用浏览器就能离线阅读，电脑上左边看代码、右边看解释，手机上按段上下对照。

[先看示例报告](https://mqguer.github.io/explain-code-changes/example.html) · [直接开始使用](#第一次使用) · [查看使用指南](https://mqguer.github.io/explain-code-changes/)

## 它能帮我看懂什么？

比如，AI 改了导出功能。现在有一条编号为 `A-17` 的记录，**标签只有三个空格，导出后会显示什么？**

| 版本 | 标签列显示什么 | 原因 |
| --- | --- | --- |
| 改动前 | 看起来是空的 | 直接写入标签，三个空格也原样保留。 |
| 改动后 | 显示 `A-17` | 去掉两端的空白后，标签没有内容，于是改用编号。 |

决定这个结果的代码在两个文件里。[示例报告](https://mqguer.github.io/explain-code-changes/example.html#change-guide-title)把它们放在同一个主题下。你可以先看[哪里去掉了编号两端的空格](https://mqguer.github.io/explain-code-changes/example.html#explain-f3-h1-r2)，再看[什么时候用编号代替标签](https://mqguer.github.io/explain-code-changes/example.html#explain-f2-h1-r2)。

助手会结合项目代码、对话、提交说明和测试解释改动原因。能从代码确认的结果会直接写明，对作者意图的推断会标为「推测」。

## 第一次使用

### 1. 在终端安装

你需要一个支持 Agent Skills、能读取项目并运行本地命令的 AI 编程助手。生成报告需要 Python 3.9 或更高版本，读取 Git 仓库的改动需要 Git。

下面的命令需要 Node.js 18 或更高版本，默认安装到 `~/.agents/skills/explain-code-changes`。如果助手使用其他目录，先展开下方的安装选项。

```sh
npx --yes --registry=https://registry.npmjs.org @gagerain/explain-code-changes install
```

<details>
<summary>安装到 Claude Code、Codex、Cursor 或自定义目录</summary>

在 `install` 后加一项参数即可。以 Claude Code 为例，直接运行这条命令。

```sh
npx --yes --registry=https://registry.npmjs.org @gagerain/explain-code-changes install --agent claude-code
```

| 使用环境 | 追加参数 | 技能目录 |
| --- | --- | --- |
| Claude Code | `--agent claude-code` | `~/.claude/skills` |
| Codex | `--agent codex` | 默认是 `~/.codex/skills`，设置了 `CODEX_HOME` 时使用其下的 `skills` |
| Cursor | `--agent cursor` | `~/.cursor/skills` |
| 其他目录 | `--skills-dir /path/to/skills` | 将示例路径换成助手读取技能的目录 |

安装器会在所选目录下创建 `explain-code-changes` 文件夹。原有的 `--codex-home DIR` 参数仍可使用。

</details>

<details>
<summary>没有 Node.js，如何手动安装？</summary>

下载或克隆本仓库，把 [`skills/explain-code-changes`](skills/explain-code-changes) 整个文件夹复制到助手的技能目录，保留文件夹名和里面的脚本、模板。复制后应能在技能目录下找到 `explain-code-changes/SKILL.md`。

</details>

### 2. 在项目里向 AI 提问

安装完成后，用 AI 编程助手打开一个有未提交改动的项目。把下面这段话发到**助手的对话框**里，就可以生成第一份报告。

```text
用 explain-code-changes 解释当前所有未提交的改动。
把相关代码放在一起，讲清楚改了什么、为什么改、哪些情况下结果会变。
生成 HTML 报告并告诉我文件位置。
```

找不到技能时，先确认助手能读取安装目录，再重新加载技能，按名称 `explain-code-changes` 查找。

### 3. 用浏览器打开报告

1. 先看 **变更导览**，选一条关心的变化，跳到对应的文件和方法。
2. 左侧用红色标出删除、绿色标出新增。右侧把相关代码放在一起讲，比如判断条件和对应的返回值。点说明里的行号，就能定位到那段代码。
3. 想核对原因，就展开 **依据与上下文**。常规导入、服务引用、测试和文档默认简写或折叠，想看原文可以展开 **查看完整差异**。

## 换个范围，怎么问？

在对话框里输入 `用 explain-code-changes`，再接上下面任意一句。文件名、提交号和版本号按项目实际情况填写。

| 想看什么 | 可以这样问 |
| --- | --- |
| 当前未提交的改动 | 解释所有未提交的改动，包括已暂存、未暂存和未跟踪的文件。 |
| 一个或多个变更列表（ChangeList） | 分别解释 `重试调整.patch` 和 `文案调整.patch` 里的改动。 |
| 一次或多次 Git 提交 | 按顺序解释 `a1b2c3d` 和 `e4f5a6b`，看看重试条件每次怎么变。 |
| 指定文件、行号或版本 | 只讲 `src/parser.py` 第 12 到 35 行。 |

如果想看两个版本的最终差异，可以说「对比 `v1.0` 和 `v1.1` 中的 `src/parser.py`，只讲这个文件的变化」。

使用 IntelliJ IDEA 的 ChangeList 时，建议把各个列表分别导出为 `.patch` 文件，再把路径发给助手。同一文件里的多组改动也能分开讲。

## 常见问题

**某段代码想看得更细，怎么办？**

可以追问「请逐行解释处理标签的那个方法，再讲讲相关测试覆盖了哪些情况」。

**代码又改了，需要从头读吗？**

保留上次生成的 HTML，把文件路径发给助手，告诉它「按相同范围刷新这份报告，先讲这次又改了什么」。

如果原报告包含[刷新数据](skills/explain-code-changes/references/report.md#刷新已有报告)，助手会核对改动和相关代码。你可以先读标有「本次新增」「本次更新」的部分，跳过「沿用说明」。

**会修改我的代码吗？**

技能只读取项目源码和 Git 记录，另行生成报告。报告里包含代码片段，分享前请确认哪些内容可以公开。

**如何更新技能？**

如果你通过 [npm](https://www.npmjs.com/package/@gagerain/explain-code-changes) 安装，在原命令末尾加上 `--update` 再运行一次，保留原来的安装位置参数。安装器会在替换前备份旧版。

## 许可证

[MIT](LICENSE)
