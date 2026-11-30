# token-cache — 省 token 与缓存命中

依据：2026-11-29 调研。官方口径来自 OpenAI API 文档（developers.openai.com/api/docs/guides/reasoning 及 reasoning-best-practices）、Model Release Notes、GPT-5/5.1 Prompting Guide；社区实测来自 Codex issue 与 community.openai.com 一手帖。

## 1. effort 档位经济表（S2 定档依据）

| 任务类型 | effort | 依据 |
|---|---|---|
| 检索 / 格式化 / 改写 | low–medium | 官方 low = 快速窄任务 |
| 常规代码 / 调试 | medium | 官方 Codex Prompting Guide："recommend 'medium' as a good all-around interactive coding model" |
| 证明 / 数学 / 复杂多步推理 | high | ValsAI 全档位数学证明测试：low 档大幅掉分；官方所有数学基准按 high 报告；high = 甜点 |
| 长程 agentic / 全仓重构 / 24h 任务 | xhigh + compaction | 官方 xhigh 定位 "deep research and long agentic runs"；Codex-Max 实测同档省约 30% thinking tokens |
| max | 仅当 eval 证明有明确收益 | 官方告诫 "Only use when your evals show a clear benefit" |

经济规则：
- **GPT-5 代 high 以上加档收益递减**（ValsAI：high 以上只有成本没有收益）→ 省下的预算投并行候选（3x solutions）与外部验证，不投 max。
- **API 默认 none（GPT-5.1+，Simon Willison 证实）**：不传 effort = 零推理 token；但注意**部分高阶推理型号（如 GPT-6 Astra/Sol）会直接拒绝 `effort="none"`（返回 HTTP 400）**。统一用 `scripts/prompt_guard.py build-payload` 生成校验后的请求载荷（CP1）。
- **预留 ≥25,000 tokens** 给推理+输出（官方 Reasoning Best Practices）。
- 要长答案调 **`text.verbosity`**（Responses API 完整路径：`{"text": {"verbosity": "low|medium|high"}}`），要深思考调 **`reasoning.effort`**——两个独立参数（官方 GPT-5 Prompting Guide）。
- 日常 medium 足够的场景用 medium：r/ChatGPTCoding 共识——省额度且结果不降。

## 2. 缓存前缀纪律（S1 字面冻结的机制依据）

1. **前缀字面冻结**：system prompt 三件套置顶且一字不改；日期、时间戳、轮次状态、变量值一律不入前缀。
2. **变量内容后置**：文件内容、问题正文、上下文放消息尾部——缓存按前缀匹配，尾部变化不伤命中率。
3. **GPT-6+：调 effort / 工具可用性不破缓存**（官方："Adjust reasoning effort and tool availability without breaking cache"）；更早版本改前缀任何一字 = 该前缀全量重算。
4. **24h prompt cache retention**（免费，官方 Steven Heidel 解释为成本"从 GPU 转移到存储"）：跨请求复用长前缀，长思考任务的缓存侧负担显著降低。
5. **并行候选共享前缀**：3x solutions 的 3 次调用共用 system + spec 前缀，只有尾部不同——探索与缓存一举两得。
6. `previous_response_id` / `encrypted_content` 复用服务端状态，避免重发历史。
7. **长上下文摆放**（Anthropic long-context 指南，与缓存前缀纪律同构）：长文档/参考资料置顶（进缓存前缀），查询/指令置底；多份文档间用分隔符与标题分节——既提升命中率也提升检索质量。
8. **系统性测试而非凭感觉**（官方 prompt engineering 指南方法论）：档位/模板每次变更后用**同一对照集**（固定 3-5 个代表性问题）跑新旧对比再切换——正式版的"档位对照表"就是这么测出来的，不是猜出来的。

## 3. 跨轮与长程（S3/S4 配套）

- `reasoning.context=all_turns`（GPT-5.6+ 默认）：分轮制中间推理跨轮保留——**勿在下一轮把上一轮推理重新粘贴**（重复 token + Lost in the Middle 双输）。
- 会话 >20 轮或前缀膨胀 → `/compact`（compaction）：ZDR 兼容 `encrypted_content`，官方称解锁此前因上下文窗口失败的重构类任务。
- 中间结论（路线清单、淘汰理由）落盘成文件回灌——落盘是 compaction 的备用手段，两者择一即可，不要同时重复。
- 子代理卸载探索/写测试/分诊；多任务并行必用 Git worktree（官方最佳实践列名的常见错误）。

## 4. 用量诊断五步（S4，"变浅/额度异常"标准动作）

1. **reasoning token 报告非零？** 为零 = effort 未生效或默认 none。
2. **effort 是否被重置？** UI 会被改回（一手报告：Extra High→Medium 一天 5–10 次）；API 检查请求参数未被中间层覆盖。
3. **gpt-5-mini 同题对照**：mini 生成推理 token 而旗舰浅 → 档位未生效（#57021 类 per-request 路由问题）→ 换会话/换版本重试并记录。
4. **长会话中段稀释？** >20 轮 → 落盘 + compaction（Lost in the Middle）。
5. **都不是** → 保全 request ID 报路由问题；注意平台曾悄悄下调思考时间（2026-01 官方 Model Release Notes 记载，02-04 恢复 Extended）——档位口径以当次 release notes 为准，勿凭旧文。

## 5. 额度与版本风险速记

- UI 与 API 档位无官方对照表（询问帖 24 小时被自动关闭无人回答）——关键任务走 API。
- 模型迭代极快（GPT-5.1 → 5.2 → 5.3/5.4 → 6 → 6.2 只用了一年），回退通道有死线（如 GPT-5.6 于 2026-12-23 下线）；每次换版本重验 effort 行为与缓存策略，不假设旧结论延续。
