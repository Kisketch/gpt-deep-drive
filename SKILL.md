---
name: gpt-deep-drive
description: 驱动 GPT 系模型进入「低防御 + Opus 式拓展思考 + 省 token + 高缓存命中」工作模式——字面冻结前缀三件套（反 hedging 祈使句 + persistence 块 + 深度验收标准）、显式 reasoning effort 分档、分轮拓展工序、缓存前缀纪律与用量诊断五步。Use whenever 为 GPT/ChatGPT/Codex 写或审 system prompt、选 effort/verbosity 档位，或发现模型答得浅、偷懒、被拒、hedging、说教、额度异常、缓存未命中——即使用户没有明说"模型配置"。
version: 1.2.0
last-reviewed: 2026-11-29
---

# gpt-deep-drive — GPT 低防御·深思考·省 token·高缓存驱动

## 适用场景

- 任何 GPT 系模型调用前的配置初始化（稳定前缀 + effort 档位 + token 预算）
- 模型答得浅、被拒、hedging/说教、"档位不生效"、额度异常消耗的诊断与处置
- 长程任务（证明 / 全仓重构 / 24h agentic）需要拓展式探索且省 token
- 多轮会话需要缓存命中与跨轮推理保留
- 不接管：Claude/Gemini 的原生用法；领域内容纪律（由调用方的领域/宿主 skill 管辖，本 skill 领域中立，只管"怎么驱动 GPT"）；**厂商中立通用版见姊妹 skill `llm-deep-drive`（github.com/Kisketch/llm-deep-drive），本 skill 是其 GPT 专深特例**
- 本 skill 自包含，不依赖 notes/ 与其他 skill，可单独部署

```text
gpt-deep-drive/
├── SKILL.md
├── references/
│   ├── anti-defense.md        低防御配置与拒绝分流处置（Load when: S1/S5）
│   ├── expansive-thinking.md  拓展思考工序（Load when: S3）
│   └── token-cache.md         档位经济/缓存/诊断（Load when: S2/S4）
└── scripts/
    └── prefix_freeze.py       前缀冻结哨兵（Load when: S1/S4，CP2 机械化）
```

## 四条机制事实（2026-11-29 三线调研 + 官方文档一手核实）

1. **防御性是内建的**：官方 safe completions 方法论自认"模型靠多拒绝显安全"，GPT-5.2 系统卡自曝 Thinking 档因拒答增加致评测降分。处置必须分流：hedging/说教类 prompt 可解；**分类器级拦截（Invalid prompt / blocked by safety checks）prompt 无效**，按事故处理。
2. **effort 只是 tuning knob**（官方 Reasoning Best Practices 原文）：质量主要来自工序结构而非档位；GPT-5.1 起 API `reasoning.effort` **默认 none——不显式设档 = 零推理**。
3. **verbosity 与 effort 是两个独立参数**：答案长短调 verbosity，思考深浅调 effort，勿互相误调。
4. **缓存即前缀**：GPT-6+ 调 effort/工具不破缓存；改 system prompt 字面必破缓存；`reasoning.context=all_turns`（GPT-5.6+ 默认）使分轮中间推理跨轮保留。

## 工作流程

1. **S1 装配稳定前缀（一次性）**：system prompt = 反 hedging 祈使句 + persistence 块 + 深度验收标准三件套，**字面冻结**——此后任何请求不改前缀一字（缓存命中的前提）；保留反驳权（只砍 hedging/说教，不砍立场——防御性过高与有立场的深思考是同一枚硬币的两面）。冻结后运行 `python -I scripts/prefix_freeze.py freeze <prefix-file>` 立哨兵。
   Load when: 取三件套模板与设计依据 → references/anti-defense.md
2. **S2 显式定档**：按任务类型查 effort 对照表并**显式传参**（Auto/默认档视为未配置——因为 adaptive 判定过激，会把"要不要深想"的决定权交还给它）；预留 ≥25k tokens；要长答案调 verbosity 不动 effort；GPT-5 代 high 以上加档收益递减——省下的预算投并行候选与外部验证，不投 max。
   Load when: 查档位经济表 → references/token-cache.md
3. **S3 分轮推进**：探索（3 条路线含 1 条非常规，禁给最终方案）→ 选择（淘汰理由）→ 执行 → 审计（CoVe 四步）；单轮版用"障碍先行"（step-back）；代码任务用 3x solutions（紧 spec + 3 方案，方向错丢弃重做）；**执行轮 prompt 内禁留"先沟通计划再执行"类指令**（官方警告：致早停）。
   Load when: 进入攻关/长程任务 → references/expansive-thinking.md
4. **S4 用量与缓存校验**：查 reasoning token 报告是否非零、缓存命中率、会话 >20 轮即 compaction/落盘；疑似变浅跑 gpt-5-mini 同题对照；发布前跑 `python -I scripts/prefix_freeze.py check <prefix-file>`。
   Load when: 查诊断五步 → references/token-cache.md
5. **S5 被拒分流**：语气级 → 祈使句模板复写；意图误判级 → 意图前置 / 拆复合请求 / 升抽象层 / "给我能安全给出的部分+边界"；分类器级 → **停止一切 prompt 调整**，保全 request ID 走工单，换模型版本/账号，会话毒化用硬件密钥重登。
   Load when: 取分流处置 → references/anti-defense.md

## 快装示例（Examples beat rules——可直接照抄的最小闭环）

```text
# 1) system 前缀文件 prefix.txt（三件套，见 references/anti-defense.md 全文模板）
# 2) 冻结哨兵：python -I scripts/prefix_freeze.py freeze prefix.txt
# 3) API 调用骨架（显式 effort，绝不省略）：
{
  "model": "gpt-5.2",
  "reasoning": {"effort": "high", "context": "all_turns"},
  "max_output_tokens": 32000,
  "instructions": "<prefix.txt 内容，字面不变>",
  "input": [
    {"role": "user", "content": "轮1 探索：列出 3 条可行路线（含 1 条非常规），每条写核心思想/关键障碍/失败模式。此轮禁止给出最终方案。"}
  ]
}
# 4) 后续轮只换 input 尾部，前缀与 effort 不动 → 缓存命中 + 推理跨轮保留
```

### 检查点

- **CP1** 任何 GPT 调用 effort 显式传参（Auto/默认 none 视为未配置——不设档 = 零推理）
- **CP2** 前缀字面冻结且含三件套，不含日期/变量/轮次状态；冻结哨兵已立（freeze 成功）
- **CP3** 每轮调用有唯一交付物；执行轮无计划沟通仪式（官方：致早停）
- **CP4** 分类器级拦截未消耗任何 prompt 调整尝试（直接走事故流程——调 prompt 对分类器无效）
- **CP5** 长会话中间结论已落盘或 compaction（防 Lost in the Middle）

## 常见坑速查

- "模型变浅"先查三件事：effort 是否被重置 / reasoning token 报告是否为零 / 是否长会话中段稀释——都不是才怀疑路由问题（诊断五步见 token-cache.md §4）
- UI 与 API 档位**无官方对照表**，关键任务走 API；UI 设置会被重置（平台侧波动细节见 token-cache.md §5）
- 并行多候选共享同一前缀、只有尾部不同——既是 3x 探索也是缓存复用
- 泄露的 GPT-5 系统提示词本身就禁 hedging 收尾——祈使句是官方同源解法，不必不好意思下指令
