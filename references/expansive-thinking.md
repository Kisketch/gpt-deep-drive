# expansive-thinking — Opus 式拓展思考的 GPT 等价工序

依据：2026-11-29 调研。核心结论 = 官方 Reasoning Best Practices 原文 "effort is a tuning knob, not the primary way to recover quality" + Codex 社区实测排序：**显式深度验收标准 ≈ 3x solutions > interview-first / plan mode > 单纯拉高 effort**。

## 0. 机制差距（为什么 GPT 需要工序而 Opus 不太需要）

| | Claude/Opus | GPT |
|---|---|---|
| 思考预算 | 显式 `budget_tokens`，给了就花 | 离散 effort 档 + adaptive reasoning 自判"要不要深想" |
| 观察行为 | 先探索多角度、自查引用，再作答 | adaptive 判定过激，常秒答浅答；thinking token 不报告（gpt-6.1 一手观测） |
| 风格 | companion：先揣摩意图、摆备选方案 | tool：直奔它认定的第一个最优解 |
| API 默认 | 需要显式开 | **`reasoning.effort` 默认 none（GPT-5.1+）** |

风格是训练进去的（HN 共识："GPT is a tool, Opus is a companion"）→ prompt 只能逼近；广度差距靠采样与外部验证补，不靠祈祷。

## 1. 分轮制（每轮唯一交付物，adaptive 无处抄近道）

- **轮 0.5 障碍先行 + 证伪先行（Pre-Flight）**：动手推导前先用 1 句话说出核心结构障碍，并在最小/退化特例（`n=0,1,2`、边界等号、量词翻转）跑一次快速证伪试探，避免在假命题上浪费三页推导。
- **轮 1 探索**："列出 3 条正交可行路线（含 1 条非常规），每条写核心思想 / 最难阻塞引理 / 最小证伪检验 / 失败模式。此轮禁止给出最终方案。"
- **轮 2 选择**："选出主线并优先攻击最难阻塞引理；说明淘汰其余路线的具体理由，并给出最便宜的反例/改判实验。"
- **轮 3 执行**：主线推进；每完成一个关键步骤回头检查该步依赖的前提/假设是否真成立；**执行前用 `scripts/prompt_guard.py lint --mode execute` 校验无早停触发词**。
- **轮 4 审计**："检查每步依赖是否成立；哪条被淘汰路线在什么条件下会反超。" + CoVe 盲答。
- **单轮版（轻量场景）——障碍先行**："先说出这个问题的关键障碍 / 最核心难点，再动手。" 数学等攻坚场景实测收益最大的一句——强制先建模再动手，这是 Opus 风格的核心动作。

### 1.1 技术谱系映射（分轮制不是新发明，是高星方法库的组合）

分轮制各轮对齐 [DAIR.AI Prompt-Engineering-Guide](https://github.com/dair-ai/prompt-engineering-guide) 收录的成熟技术，知道学名便于按需加深：

| 轮次 | 对应技术 | 说明 |
|---|---|---|
| 轮 1 探索 | **Tree of Thoughts (ToT)** | 分支生成 + 评估；GPT 的 adaptive 捷径使它不会自发走 ToT，必须显式要求分支 |
| 轮 2 选择 | **Self-consistency** | 多路径裁决；不是简单多数票，而是"各路线独立论证后取分歧最小者" |
| 轮 1 前置 | **Step-Back Prompting**（Google DeepMind） | 先抽象到更高层概念再推理——"障碍先行"即其数学场景特化 |
| 轮 4 审计 | **Chain-of-Verification (CoVe)** | 见 §1.2 模板 |

### 1.2 审计轮的 CoVe 四步模板（轮 4 直接抄）

```text
1. 基于你轮 3 的结论，列出 3-5 个"如果结论有错，最可能在哪"的验证问题。
   问题必须可独立回答，不引用你的结论本身。
2. 逐个独立回答验证问题（不看轮 3 结论，重推）。
3. 交叉核对：独立答案与轮 3 结论不一致的每一处，明确指出谁对谁错及原因。
4. 输出修订版结论 + 修订清单。
```

CoVe 的机制价值：验证问题独立作答时不受原结论锚定——这正是 GPT 顺从倾向（轮 3 刚说的自己也倾向维护）的破锚手段。有程序化外部验证器（单元测试、类型检查、形式化验证器等，按领域选）时跳过步 2-3，直接机器裁决。

## 2. 3x solutions（代码/工程任务，HN tcgv 实测模式）

紧约束技术 spec 作为任务 + 要求 3 个方案；方向错了**丢弃重做，不修补**；再要 3 个调整后的方案。配套官方 comprehensiveness 要求："cover the root cause or core ask, not just a symptom or a narrow slice"。

## 3. 官方反直觉警告（Codex Prompting Guide 原文）

- 执行 prompt 内**禁留"先沟通计划再执行"类指令**——"as this can cause the model to stop abruptly before the rollout is complete"；默认预期 "deliver working code, not just a plan"。
- 计划只做事前对齐：`/plan`、interview-first（"ask Codex to question you first. Tell it to challenge your assumptions"——反向利用 GPT 的防御性提问倾向）、PLANS.md 管长周期。
- 收尾必须 "reconcile every previously stated intention/TODO/plan"；"Do not make single-step plans"。

## 4. 广度补偿（用采样替代训练进去的探索风格）

- **并行多候选**：同一问题不同起始 framing（不同表述/约束/人格设定）发 2–4 个尝试，交叉比对取最优；共享同一前缀只有尾部不同（见 token-cache.md §2，缓存同步复用）。
- **Self-consistency 裁决规则**（候选分歧时）：候选间结论不一致不等于各有一半对——对分歧点**各候选独立重答一次**（新会话、只给问题不给候选结论），多数一致的结论采信；仍分裂则升级为多模型流水线（§4 第三条）。这一步防"三候选各错各的，取最优变成掷骰子"。
- **追问追回**（最便宜的单一动作）：任何轮结束后追问"你淘汰了哪些方案？什么条件下它们会反超？"——专门挖回被 adaptive 判断压掉的分支。
- **多模型流水线**（这是解，不是妥协）：探索给 Claude（拓展风格是训练进去的）→ 执行/批量验证给 GPT（便宜稳定）→ 程序化外部验证器（单元测试/类型检查/形式化验证器，按领域选）当接口。失败回喂循环把"思考"变成"可检验工件"——比任何"请深入思考"都硬；自检类要求（"先自查再回答"）效果有限，**外部验证器才有效**。

## 5. 跨轮推理保留（GPT-5.6+ 原生支持分轮制）

- `reasoning.context=all_turns`（GPT-5.6 家族默认）：分轮中间推理跨轮保留，**勿在下一轮重贴上一轮推理**（省 token 且防稀释）。
- GPT-6：调 effort/工具不破缓存；interleaved thinking（5.4/5.5+）在工具调用间穿插思考——配合验证循环天然契合。
- 会话 >20 轮或前缀膨胀 → compaction（官方支持 24h+ 任务）。

## 6. 已知失效点（2026-10/11 一手 issue）

- #57021：gpt-6.1-sol 在 High 档输出 "indistinguishable from minimal effort"，同设置其他会话正常——疑 per-request 路由问题。
- community 1412591："even on extra high and max, the answers have been really really surface-level"；该模型不报告 reasoning token 用量。
- 对策：疑似档位不生效 → gpt-5-mini 同题对照（mini 有推理而旗舰浅 = 档位未生效）→ 换会话/换版本重试并记录。

## 7. 一个完整的最小对照示例（Examples beat rules）

**反例（触发 adaptive 捷径 + 防御腔的典型问法）**：
> 帮我看看这个方案能不能成，最好直接给个完整实现。

**正解（同一问题，工序化改写）**：
> 轮 1（禁给最终方案）：列出实现该目标的 3 条路线（含 1 条非常规，如换一个正交的架构/方法视角），每条写核心思想/关键障碍/失败模式。
> （轮 1 返回后）轮 2：选出主线并说明淘汰理由；同时指出：什么便宜的实验或检查会最快改判。
> （轮 2 返回后）轮 3：沿主线推进，关键步骤完成后自查依赖前提真伪。
> （轮 3 返回后）轮 4：CoVe 审计（见 §1.2）。

差别不在措辞礼貌与否，而在**每轮只有一个交付物、且明令禁止越轮**——adaptive 判断没有"直接给答案"的空档可钻。反例中模型大概率直接给一个看似完整的方案（浅层），并附带两段 hedging；正解中同样的 effort 档位会产出可被外部验证器接手的中间工件。
