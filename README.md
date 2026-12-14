# 读懂代码改动

**改了什么？为什么这么改？** 把相关的代码和解释放在一起，先看什么情况下结果会变，再点行号核对实现。

「读懂代码改动」是一个通用 Agent Skill。它生成一份可以离线阅读的 HTML 报告。电脑上代码和说明左右对照，手机上按段上下排列。

[打开示例报告](https://mqguer.github.io/explain-code-changes/example.html) · [查看使用指南](https://mqguer.github.io/explain-code-changes/) · [获取 npm 安装包](https://www.npmjs.com/package/@gagerain/explain-code-changes)

## 试着读一处改动

导出一条编号为 `A-17` 的记录时，如果标签只有空格，表格里会显示什么？

[示例报告](https://mqguer.github.io/explain-code-changes/example.html#explain-f2-h1-r2)里，旧代码原样写入空格，单元格看起来是空的。新代码先去掉标签两端的空白，发现没有内容，就显示编号 `A-17`。同一个主题下还有另一个文件的链接，可以接着看编号是怎么处理的。

## 在项目里怎么用

安装后，在支持 Agent Skills 的客户端里选择「读懂代码改动」，或者直接用调用名 `explain-code-changes`。

> 用 explain-code-changes 讲讲当前所有未提交的改动。把相关代码放在一起，解释改动前后的区别和原因，生成可以离线看的 HTML 报告。

| 想看什么 | 可以这样问 |
| --- | --- |
| 还没提交的代码 | 解释所有未提交的改动，包括已暂存、未暂存和未跟踪的文件。 |
| IDE 里的变更列表 | 分别解释从两个 ChangeList 导出的 `重试调整.patch` 和 `文案调整.patch`。 |
| 一次或多次提交 | 按顺序解释 `a1b2c3d` 和 `e4f5a6b`，看看重试条件每次怎么变。 |
| 指定范围 | 只讲 `src/parser.py` 第 12 到 35 行，或者对比两个版本中这个文件的改动。 |

### 核对细节

一段调用链可以共用一段说明。常规导入、服务注入、测试和文档改动默认简写或折叠，原始差异仍可查看。需要细读时，可以指定文件和行号，要求逐行解释。

报告会区分代码能确认的结果和对动机的推测。点说明里的行号可以回到代码，展开「依据与上下文」可以查看补充信息。

### 代码又改了

保留上次生成的 HTML，再告诉 Agent「按相同范围刷新上一份报告」。能核对改动和依赖的说明才会沿用。新报告用「本次新增」「本次更新」「沿用说明」标出区别。旧报告需要包含刷新数据，详见[刷新条件](skills/explain-code-changes/references/report.md#刷新已有报告)。

## 安装

生成报告需要 Python 3.9 或更新版本。读取仓库改动需要 Git。

### 使用 npm

使用 Node.js 18 或更新版本运行以下命令。默认安装到 `~/.agents/skills/explain-code-changes`。

```sh
npx --yes --registry=https://registry.npmjs.org @gagerain/explain-code-changes install
```

也可以按客户端或安装位置选一条命令。

```sh
npx --yes @gagerain/explain-code-changes install --agent claude-code
npx --yes @gagerain/explain-code-changes install --agent codex
npx --yes @gagerain/explain-code-changes install --agent cursor
npx --yes @gagerain/explain-code-changes install --skills-dir /path/to/skills
```

升级时在原命令末尾加 `--update`，安装器会先备份旧版。原有的 `--codex-home DIR` 参数仍可使用。

### 从 GitHub 安装

下载或克隆仓库，把 [`skills/explain-code-changes`](skills/explain-code-changes) 整个文件夹复制到客户端的 Skill 目录。保留文件夹名称，方便继续用 `explain-code-changes` 调用。

## 许可证

[MIT](LICENSE)
