<div align="center">

<img src="docs/assets/hero-banner.svg" alt="Antigravity Codex Anchor Banner" width="100%" />

<br />
<br />

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?style=flat-square&logo=python&logoColor=white)](hooks/codex_anchor.py)
[![Antigravity: App · IDE · CLI](https://img.shields.io/badge/Antigravity-App%20%C2%B7%20IDE%20%C2%B7%20CLI-38BDF8.svg?style=flat-square)](#3-工作原理)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-%E9%9B%B6%E7%AC%AC%E4%B8%89%E6%96%B9%E4%BE%9D%E8%B5%96-10B981.svg?style=flat-square)](#4-快速开始)
[![Steady-State Overhead: 0](https://img.shields.io/badge/%E7%A8%B3%E6%80%81%E7%BC%93%E5%AD%98%E6%8D%9F%E8%80%97-0%25-818CF8.svg?style=flat-square)](#5-参数配置与能力边界)

<p>
  <strong>为 Google Antigravity 复刻 OpenAI Codex 级的长对话上下文与约束保留体验——零感运行、用户需求原文结转、硬约束置顶、压缩后单次近因重锚，且日常轮次对 KV Cache 零损耗。</strong>
</p>

<p>
  🌐 <a href="README.md">English</a> · <strong>简体中文</strong> · <a href="README.ja.md">日本語</a>
</p>

<p>
  <a href="#1-为什么需要-antigravity-codex-anchor">核心原理对比</a> •
  <a href="#2-效果与界面预览">效果预览</a> •
  <a href="#3-工作原理">工作流程</a> •
  <a href="#4-快速开始">快速部署</a> •
  <a href="#5-参数配置与能力边界">调优与边界</a> •
  <a href="#6-同步开发与回滚">同步与卸载</a>
</p>

</div>

---

## 1. 为什么需要 Antigravity Codex Anchor？

在超长多轮对话中，**OpenAI Codex** 即使经历十几、二十次上下文窗口切换依然能牢记早期要求和禁令，核心原因在于两点架构设计：
1. 它在每次压缩时不仅生成摘要，还会按从新到旧的顺序把高达 **64k tokens 的真实 `user` 消息原文**直接带入下一个窗口；
2. 每次压缩后，它会从磁盘和配置重新渲染 `WorldState`（含 `AGENTS.md`、策略与环境上下文），并精准拼接到**最新用户消息之前的近因位置**。

而在 **Google Antigravity** 中，虽然 `GEMINI.md` / `AGENTS.md` 与 `always_on` 规则能够跨压缩存活，但你在对话过程中**口头补充的要求、否定性约束（“不要改 X”、“必须保持 Y”）**只存在于普通对话轨迹中。当 `CHECKPOINT` 把 350k–530k tokens 的历史压缩成约 4k–8k tokens 的文本摘要时，早期约束就会迅速被概括、稀释甚至遗忘。

**Antigravity Codex Anchor** 基于 Antigravity 原生 `PreInvocation` + `PostToolUse` Hook 与全局 `always_on` 规则，完整复刻了 Codex 的无感防失忆体验：

| 能力维度 | 原生 Antigravity | OpenAI Codex | Antigravity + Codex Anchor |
|---|---|---|---|
| **对话中临时提的约束** | 随旧轨迹被 `CHECKPOINT` 有损概括 | 64k tokens `user` 原文结转 | **置顶 Turn #1 + 48k 字符原文结转 + 双语硬约束提取** |
| **压缩后近因重锚定** | 仅保留按比例截断的近期请求与摘要 | `WorldState` 在近因位置重建 | **每次新 `CHECKPOINT` 后仅触发 1 次 `injectSteps.systemMessage`** |
| **日常轮次 KV Cache 损耗** | 基准 | 增量 Diff（无变更则 0 注入） | **普通轮次直接返回 `{}`（约 50 ms，0 额外 token）** |
| **自动压缩与 `/compact` 兼容** | 原生支持 | 原生支持 | **同时精准捕获自动压缩与手动 `/compact`（`CP -> USER_INPUT`）** |
| **已改文件与 Artifact 追踪** | 依赖摘要回忆 | 工具/隐状态维护 | **`PostToolUse` 增量记录文件路径 + 自动扫描会话 Artifact** |

---

## 2. 效果与界面预览

<p align="center">
  <img src="docs/assets/before-after-comparison.svg" alt="使用前后对比" width="100%" />
</p>

<p align="center">
  <img src="docs/assets/ui-anchor-preview.svg" alt="聊天界面提示与模型回注结构预览" width="100%" />
</p>

---

## 3. 工作原理

<p align="center">
  <img src="docs/assets/architecture-flow.svg" alt="四阶段执行架构图" width="100%" />
</p>

1. **稳态零损耗（`PreInvocation` + `PostToolUse`）**：
   - 普通对话轮次只要没有新的 `CHECKPOINT (status="DONE")`，脚本立即返回 `{}`，不增加任何上下文体积，不破坏 Prompt Cache。
   - `PostToolUse` 在后台静默追踪 `write_file`、`edit_file`、`replace_file_content`、`multi_replace_file_content` 触碰过的文件路径，按 `conversationId` 隔离并以原子方式落盘。
2. **双模式压缩检测（自动压缩 + 手动 `/compact`）**：
   - 对 `transcriptPath` 执行 512 KB 尾部扫描（必要时自动回退全量读取），定位最新的 `CHECKPOINT (status="DONE")` `step_index`。
   - 对比状态文件中的 `last_anchored_cp_step`，不仅支持自动压缩（`CHECKPOINT -> PLANNER_RESPONSE`），也兼容手动 `/compact`（`CHECKPOINT -> USER_INPUT -> PLANNER_RESPONSE`）。
3. **原文结转与截断恢复**：
   - 解析全量 `USER_INPUT` 记录，若遇到带 `"content"` 截断标记的条目会自动读取同目录 `transcript_full.jsonl` 补全原文，并剥离 `<ADDITIONAL_METADATA>` 模版噪音。
   - 强制置顶 **Turn #1 原始需求**，其余预算按从新到旧保留最多 `48,000` 字符 / `60` 轮对话原文，并跨全量轮次提取含“必须 / 禁止 / 不要 / 只能 / must / never”等关键词的硬约束条目。
4. **单次近因回注 + 全局配套规则**：
   - 通过 `injectSteps[0].systemMessage` 在压缩后第一时间一次性回注全部锚定信息（同时用 `metadata.user_markdown` 在前端渲染一行状态提示），配合轻量级全局规则 [`rules/codex-context-anchor.md`](rules/codex-context-anchor.md) 确保模型优先服从原文约束并在需要代码细节时主动 `read_file`。

---

## 4. 快速开始

### Windows (PowerShell 一键部署)

```powershell
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
.\scripts\install.ps1
```

> 若 Python 不在环境变量 `PATH` 中，可显式指定：`-PythonPath "C:\path\to\python.exe"`。

### macOS / Linux (Bash 一键部署)

```bash
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
chmod +x scripts/install.sh scripts/uninstall.sh
./scripts/install.sh
```

安装脚本会自动把原有的 `~/.gemini/config/hooks.json` 备份为 `hooks.json.pre-codex-anchor.bak`，并以无损合并方式写入 `"codex-context-anchor"`，不会影响你已有的其他 Hook。安装完成后**重启 Antigravity App / IDE（或新开 CLI 会话）**即可生效。

### 手动配置示例（`~/.gemini/config/hooks.json`）

<details>
<summary>点击展开手动配置 JSON 片段</summary>

将 [`hooks/codex_anchor.py`](hooks/codex_anchor.py) 复制到 `~/.gemini/config/hooks/codex_anchor.py`，将 [`rules/codex-context-anchor.md`](rules/codex-context-anchor.md) 复制到 `~/.gemini/config/rules/codex-context-anchor.md`，并在 `hooks.json` 中合并以下配置：

```json
{
  "codex-context-anchor": {
    "enabled": true,
    "PreInvocation": [
      {
        "type": "command",
        "command": "python3 hooks/codex_anchor.py",
        "timeout": 5
      }
    ],
    "PostToolUse": [
      {
        "matcher": "write_file|edit_file|replace_file_content|multi_replace_file_content",
        "hooks": [
          {
            "type": "command",
            "command": "python3 hooks/codex_anchor.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

</details>

---

## 5. 参数配置与能力边界

### 可调参数（位于 [`hooks/codex_anchor.py`](hooks/codex_anchor.py)）

| 参数 / 环境变量 | 默认值 | 说明 |
|---|---|---|
| `MAX_VERBATIM_CHARS` | `48_000` | 压缩后回注的用户历史原文总字符预算 |
| `MAX_VERBATIM_PROMPTS` | `60` | 最多原文结转的用户消息轮数 |
| `MAX_FIRST_PROMPT_CHARS` | `4_000` | 置顶的第 1 轮原始需求最大长度 |
| `MAX_PINNED_CONSTRAINTS` / `MAX_PINNED_CHARS` | `40` / `6_000` | 跨全量轮次提取的硬约束上限 |
| `MAX_MODIFIED_FILES` | `25` | 每个会话追踪的最近修改文件上限 |
| `CODEX_ANCHOR_STATE_DIR` | `hooks/anchor_state/` | 可选环境变量，用于覆盖状态存储目录（测试隔离用） |

### 诚实边界说明

- **可达到约 95% 体感一致的部分**：跨任意次压缩的用户需求原文保留、否定性硬约束不遗漏、压缩后近因位置自动重锚、修改文件与 Artifact 清单指引、以及稳态对话 0 缓存开销。
- **平台层面无法 1:1 复刻的部分**：Codex V2 压缩使用的服务端加密隐状态 `ResponseItem::Compaction { encrypted_content }` 依赖 OpenAI 闭源 Responses API 与模型联合训练。因此对于压缩前看过的大量代码细节或报错栈，本方案通过配套 `always_on` 规则引导模型根据文件清单重新 `read_file`，而非凭空猜测。
- **深度技术调研文档**：完整对比研究见 [`docs/architecture-research.zh-CN.md`](docs/architecture-research.zh-CN.md)。

---

## 6. 同步开发与回滚

运行零依赖单元测试套件：

```bash
python -m unittest discover -s tests -v
```

在本地修改后一键同步 `~/.gemini/config/`、跑测试并推送到 GitHub：

```powershell
# 以仓库为准同步到本机实时配置，跑测试并推送到 origin/main
.\scripts\sync-and-push.ps1 -ToLive -CommitMessage "feat: refine constraint extraction"

# 或把在实时环境调试好的改动同步回仓库、跑测试并推送
.\scripts\sync-and-push.ps1 -FromLive -CommitMessage "chore: sync live hook updates"
```

### 卸载与回滚

```powershell
# Windows（附加 -PurgeState 可同时清理 anchor_state/）
.\scripts\uninstall.ps1
```

```bash
# macOS / Linux（附加 --purge-state 可同时清理 anchor_state/）
./scripts/uninstall.sh
```

也可随时在 `~/.gemini/config/hooks.json` 中将 `"codex-context-anchor"` 下的 `"enabled"` 改为 `false` 一键暂停。

---

## 开源协议

MIT © 2026 [moonrzz](https://github.com/moonrzz)
