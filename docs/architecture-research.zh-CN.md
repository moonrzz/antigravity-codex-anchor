# 技术调研笔记：Codex 与 Antigravity 上下文压缩与防失忆机制对比

> 本文档为开源项目的脱敏架构调研总结，说明为何 OpenAI Codex 在超长对话中仍能稳定记住早期约束、为何 Google Antigravity 在压缩后容易丢失对话内约束，以及 `antigravity-codex-anchor` 的针对性解决思路。

---

## 1. OpenAI Codex 的核心保真机制

1. **固定层与动态世界状态分离（`WorldState`）**
   - Codex 将模型基础指令与工具声明置于固定前缀（`Placement::Prefix`），将 `AGENTS.md`、Developer 策略、权限、`memory_summary.md` 与环境上下文合并为 `WorldState`。
   - 稳态对话轮次采用增量 Diff（无变化则 0 注入）。
   - **每次压缩后**，Codex 从磁盘/配置重新渲染完整 `WorldState`，并拼接到**已保留用户消息之后、最新一条真实用户消息之前**（近因位置最优，彻底规避“中间遗忘”和摘要逐代失真）。
2. **大规模用户原文结转（`RETAINED_MESSAGE_TOKEN_BUDGET = 64_000`）**
   - Remote V2 压缩除生成不透明加密隐状态 `ResponseItem::Compaction { encrypted_content }` 外，还会按**从新到旧**的顺序在 `64,000 tokens` 预算内原文保留真实 `user` 消息、`HookPrompt` 等条目（本地非远程压缩模式下亦有 `20,000 tokens` 预算）。
   - 由于用户提问通常远短于模型推理与工具输出，哪怕经过二十余次上下文窗口切换，早期核心需求依然逐字留在上下文中。
3. **显式 Pin 与并发保护**
   - 标记了 `retain_across_windows = true` 的条目在预算外强制保留；后台压缩提交时会校对目标更新与历史版本，防止正在压缩期间的新增目标被覆盖。

---

## 2. Antigravity 压缩后失忆的根因

1. **普通对话约束停留在历史轨迹中**
   - 只有 `GEMINI.md`、`AGENTS.md` 与 `trigger: always_on` 的规则文件会作为不可压缩系统开销跨压缩存活（受单文件 24,000 字节与总计 20,000 tokens 预算约束，超限会静默降级为文件路径指针）。
   - 对话中途用户临时补充的限制条件、否定性规则、口头约定位于普通轨迹（`USER_INPUT` / `PLANNER_RESPONSE` / 工具结果）中。
2. **有损文本摘要 `CHECKPOINT` + 有限回放**
   - 当上下文接近上限或执行 `/compact` 时，Antigravity 生成一条 `CHECKPOINT (status="DONE")` 文本摘要替换旧轨迹（压缩率通常 >90%），除近期按比例分配的用户请求、Session Artifacts、活跃子代理和附件外，早期约束高度依赖摘要文本质量，多轮压缩后出现退化。
3. **Hook `injectSteps.systemMessage` 的生命周期特征**
   - `SessionStart` 或压缩前 `PreInvocation` 注入的 `systemMessage` 属于对话轨迹步骤，一旦发生 `CHECKPOINT` 同样会被摘要压缩掉；
   - 若在每次 `PreInvocation` 无条件重复注入，又会造成轨迹膨胀并打断 Prompt Cache（导致 `cache_read_tokens` 归零）。

---

## 3. 为什么选择当前架构（`PreInvocation` 单次重锚 + 全局规则）

| 备选方案 | 优点 | 缺陷 | 结论 |
|---|---|---|---|
| **方案 A（本仓库采用）：压缩后单次 `PreInvocation` 原文结转 + `always_on` 规则** | 按 `conversationId` 彻底隔离；普通轮次返回 `{}` 零缓存损耗；直接读取 `transcript.jsonl` 全量原文，不依赖人工手动记账 | 无法直接修改 Antigravity App 内置摘要 Prompt | **最接近 Codex 无感体验** |
| 方案 B：Hook 动态改写工作区 `AGENTS.md` / `.agents/rules/` | 位于系统提示顶部 | 多窗口并发存在文件覆盖竞争；每次改动都破坏前缀 KV Cache；挤占 20k 规则预算 | 不推荐 |
| 方案 C：仅依赖跨会话记忆插件（如 Hindsight / KIs） | 适合跨会话仓库知识积累 | 只在会话启动/`Stop`/定时任务触发，无法解决单次长会话中段 `CHECKPOINT` 失忆 | 仅作跨会话补充 |

---

## 4. 关键实现细节

- **兼顾自动压缩与手动 `/compact`**：自动压缩写 `CHECKPOINT -> PLANNER_RESPONSE`，而无参数 `/compact` 写 `CHECKPOINT -> USER_INPUT -> PLANNER_RESPONSE`。因此不能只判断“最后一条是不是 `CHECKPOINT`”，而是逆向扫描找出最大的 `CHECKPOINT (status="DONE")` `step_index`，并与每个会话独立的 `last_anchored_cp_step` 比较。
- **自动回读 `transcript_full.jsonl`**：当超长 `USER_INPUT` 在 `transcript.jsonl` 中带有 `"truncated_fields": ["content"]` 时，按 `step_index` 检索同目录 `transcript_full.jsonl`，保证原始需求不因日志裁剪而缺字。
- **稳健降级**：脚本全栈仅使用 Python 标准库，任何解析异常都会兜底打印 `{}` 并以退出码 `0` 返回，绝不阻塞 Antigravity 主流程。
