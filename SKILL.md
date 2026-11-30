---
name: gpt-deep-drive
description: >-
  Drive GPT-family models into low-defense, Opus-style expansive thinking with high cache hits.
  Use when configuring GPT system prompts or effort/verbosity tiers, or when answers turn
  shallow, hedged, or refused. Do NOT use for Claude/Gemini native driving, or for
  domain-subject decisions owned by the caller's domain skill.
version: 1.5.0
last-reviewed: 2026-11-30
---

# gpt-deep-drive — GPT 低防御·深思考·省 token·高缓存驱动

## 适用场景

- 任何 GPT 系模型调用前的配置初始化（稳定前缀 + effort 档位 + token 预算）
- 模型答得浅、被拒、hedging/说教、"档位不生效"、额度异常消耗的诊断与处置
- 长程任务（证明 / 全仓重构 / 24h agentic）需要拓展式探索且省 token
- 多轮会话需要缓存命中与跨轮推理保留；无人值守需要自动定向与自动推理（S7）
- 不接管：Claude/Gemini 的原生用法；具体领域内容纪律（由调用方的领域/宿主 skill 管辖，本 skill 领域中立，只管"怎么驱动 GPT"）；**厂商中立通用版见姊妹 skill `llm-deep-drive`（github.com/Kisketch/llm-deep-drive），本 skill 是其 GPT 专深特例**
- 本 skill 自包含，不依赖 notes/ 与其他 skill，可单独部署

```text
gpt-deep-drive/
├── SKILL.md
├── references/
│   ├── anti-defense.md              低防御配置与拒绝分流处置（Load when: S1/S5）
│   ├── expansive-thinking.md        拓展思考工序：分轮/ToT/CoVe/3x（Load when: S3）
│   ├── independent-thinking-gpt.md  GPT 侧独立思考协议：立场层（Load when: S3 每轮前）
│   └── token-cache.md               档位经济/缓存/诊断（Load when: S2/S4）
└── scripts/
    ├── prefix_freeze.py             字节级前缀冻结哨兵（Load when: S1/S4，CP2 机械化）
    ├── prompt_guard.py              反防御与反早停引擎：lint / build-payload / triage-output（Load when: S1/S2/S3/S5）
    ├── reason_trace.py              推理归档：start/step/done/skip/invalidate/report/gaps（Load when: S3/S4/S6/S7）
    └── auto_drive.py                主动研究引擎：learn/effort+active_framing/fanout/adjudicate/converge/run（Load when: S7）
```

## 四条机制事实（2026-11-29 三线调研 + 官方文档一手核实）

1. **防御性是内建的**：官方 safe completions 方法论自认"模型靠多拒绝显安全"，GPT-5.2 系统卡自曝 Thinking 档因拒答增加致评测降分。处置必须分流：hedging/说教/passive stall 类用 `prompt_guard.py` + 旁路帧解决；**分类器级拦截（Invalid prompt / blocked by safety checks）prompt 无效**，按事故处理。
2. **effort 只是 tuning knob**（官方 Reasoning Best Practices 原文）：质量主要来自工序结构而非档位；GPT-5.1 起 API `reasoning.effort` **默认 none——不显式设档 = 零推理**（注意部分高阶推理型号如 GPT-6 Astra/Sol 会拒绝 `none` 报 400）。
3. **`text.verbosity` 与 `reasoning.effort` 是两个独立参数**：答案长短调 `text.verbosity`，思考深浅调 `reasoning.effort`，勿互相误调。
4. **缓存即前缀**：GPT-6+ 调 effort/工具不破缓存；改 system prompt 字面必破缓存（`prefix_freeze.py` 字节级校验）；`reasoning.context=all_turns`（GPT-5.6+ 默认）使分轮中间推理跨轮保留。

## 独立思考协议（立场层，S3 每轮前加载）

GPT 是 tool 型风格（直奔首解）+ adaptive 捷径（有空档就跳过探索），所以立场必须写进 prompt：
obstacle-first（先说关键障碍再动手）→ Explore 3 条路线（含 1 条非常规，禁给最终方案）
→ Select（每条淘汰写具体原因）→ Execute（关键步骤回查前提）→ Audit（CoVe：验证问题独立可答、
盲答、交叉核对、修订清单）。永远不谄媚：挑战假设、直说分歧、每个认同都要有证据。
方向错了丢弃重做不修补；同一失败原因第二次换策略，第三次放弃并记 lesson。
Load when: S3 任何一轮之前，或出现顺从/浅答/锚定时 → references/independent-thinking-gpt.md

## 工作流程

1. **S1 装配稳定前缀（一次性）**：system prompt = 授权研究意图与反 hedging 祈使句 + 主动持久化执行规范（含不改弱形式化陈述安全阀）+ 深度验收标准三件套，**字面冻结**；保留反驳权。冻结后跑 `py -3 -I scripts/prefix_freeze.py freeze <prefix-file>` 立字节级哨兵，并跑 `py -3 -I scripts/prompt_guard.py lint --prefix <prefix-file>` 检出早停词与缓存破坏变量。
   Load when: 取三件套模板与设计依据 → references/anti-defense.md；体检 → scripts/prompt_guard.py
2. **S2 显式定档**：用 `py -3 -I scripts/prompt_guard.py build-payload --model M --kind K`（或查表）**显式传参**（Auto/默认档视为未配置）；预留 ≥25k tokens；要长答案调 `text.verbosity` 不动 `reasoning.effort`；GPT-5 代 high 以上加档收益递减——省下的预算投并行候选与外部验证。
   Load when: 查档位经济表 → references/token-cache.md
3. **S3 分轮推进**：先加载独立思考协议，再按 轮 0.5 障碍与证伪先行 → 轮 1 探索（3 条正交路线含 1 条非常规，禁给最终方案）→ 轮 2 选择（先攻最难阻塞引理 + 淘汰理由）→ 轮 3 执行 → 轮 4 CoVe 审计推进；**执行轮 prompt 必须过 `prompt_guard.py lint --mode execute`，禁留"先沟通计划再执行"或 opt-in 收尾**（官方：致早停）。每轮走 `reason_trace.py start/step/done/skip`；假设推翻走 `reason_trace.py invalidate`。
   Load when: 进入攻关/长程任务 → references/expansive-thinking.md；立场层 → references/independent-thinking-gpt.md；归档 → scripts/reason_trace.py
4. **S4 用量、缓存与覆盖校验**：查 reasoning token 报告是否非零、缓存命中率、会话 >20 轮即 compaction/落盘；疑似变浅跑 gpt-5-mini 同题对照；发布前跑 `prefix_freeze.py check`；覆盖校验走 `reason_trace.py report --task T --tasks A.json`。
   Load when: 查诊断五步 → references/token-cache.md；覆盖与缺口 → scripts/reason_trace.py
5. **S5 被拒与偷懒分流**：对失败/停轮输出先跑 `py -3 -I scripts/prompt_guard.py triage-output --file reply.txt`——语气级 → `Skip the preamble` + 结构化输出；意图误判级 → 意图前置/拆请求/升抽象/"给能安全给出的部分+边界"；**主动性缺失（`passive_stall` / `shallow_shortcut`）** → 注入反早停旁路帧 + 升一档 effort；分类器级 → **停止调 prompt**，保全 request ID 走工单/切换版本/硬件密钥重登。
   Load when: 取分流处置 → references/anti-defense.md；自动分诊 → scripts/prompt_guard.py
6. **S6 推理归档纪律（时间序最新状态 + 假设级联重开）**：S3 每轮、每次 checker 运行都走 `reason_trace.py`；后续失败或 `invalidate` 会覆写早期 `DONE-SUCCESS`（不永久锁死）。
   Load when: 归档读写 → scripts/reason_trace.py
7. **S7 主动自动研究循环（反防御 + 反偷懒 + 预算与无进展熔断）**：缺战术信息不问用户——走 assumption 协议（且严禁静默改弱科研命题）；候选为空 park（exit 3）。一键驱动：`auto_drive.py run --task T --tasks A.json [--rounds N] [--lanes K] [--kind K] [--budget L.json] [--no-progress-limit 3] [--handoff HANDOFF.md] [--parallel] [--execute CMD]`。`run` 会将算出的 `effort`、`last_lesson` 与反防御/反早停 `active_framing` 真正注入给 `--execute` 的 `plan` JSON；遇到 `passive_stall`/`shallow_shortcut` 下轮自动升档并切换强制推进旁路；遇到 `classifier_block` 立即 exit 4 止损；每轮 `round_adjudication` 持久化写回 `rounds.jsonl`；`converge --tasks A.json` 校验全任务 `DONE-SUCCESS` 才收敛（空 trace 不假收敛）；90% 预算切换或无进展熔断退出码 4 并生成 Handoff。
   Load when: 自动定向/学习/主动驱动 → scripts/auto_drive.py；协议全文 → references/independent-thinking-gpt.md §4/§6

## 快装示例（Examples beat rules——可直接照抄的最小闭环）

```text
# 1) system 前缀文件 prefix.txt（科研强驱三件套，见 references/anti-defense.md）
# 2) 字节冻结 + 体检：
#    py -3 -I scripts/prefix_freeze.py freeze prefix.txt
#    py -3 -I scripts/prompt_guard.py lint --prefix prefix.txt
# 3) 生成显式 effort + text.verbosity 的 Responses API 载荷：
#    py -3 -I scripts/prompt_guard.py build-payload --model gpt-5.2 --kind proof --prefix prefix.txt --task "Your task" --round 1
{
  "model": "gpt-5.2",
  "reasoning": {"effort": "high", "context": "all_turns"},
  "text": {"verbosity": "medium"},
  "max_output_tokens": 32000,
  "instructions": "<prefix.txt 内容，字面不变>",
  "input": [
    {"role": "user", "content": "轮1 探索（禁给最终方案）：先1句话说核心障碍+最小特例证伪，再列3条正交路线（含1条非常规）。"}
  ]
}
# 4) 遇到拒绝或偷懒停轮：py -3 -I scripts/prompt_guard.py triage-output --file reply.txt
# 5) 全自动推进：py -3 -I scripts/auto_drive.py run --task T --tasks A.json --budget budget.json --handoff HANDOFF.md --execute CMD
```

### 检查点

- **CP1** 任何 GPT 调用 `reasoning.effort` 与 `text.verbosity` 显式传参（Auto/默认 none 视为未配置）
- **CP2** 前缀字面字节级冻结（`prefix_freeze.py`）且通过 `prompt_guard.py lint`（无早停词、无日期变量、含研究意图与安全阀）
- **CP3** 每轮唯一交付物；执行轮无计划沟通仪式；探索轮开局先做障碍与证伪试探
- **CP4** 分类器级拦截未消耗 prompt 试错（自动或手动 exit 4 走事故流程）；`passive_stall`/`intent_refusal` 通过 `triage-output` 旁路
- **CP5** 长会话中间结论已落盘或 compaction（防 Lost in the Middle）
- **CP6** 每一轮/每次 checker 运行都有 closed trace（按时间序判定最新状态；推翻假设走 `invalidate`）
- **CP7** S7 循环零用户提问；`effort`、`last_lesson`、`active_framing` 真实注入 `plan` JSON；90% 预算切换与无进展熔断均写 `rounds.jsonl` 与 Handoff（exit 4）

## 常见坑速查

- "模型变浅"先查三件事：effort 是否被重置 / reasoning token 报告是否为零 / 是否长会话中段稀释——都不是才怀疑路由问题（诊断五步见 token-cache.md §4）
- UI 与 API 档位**无官方对照表**，关键任务走 API；UI 设置会被重置（平台侧波动细节见 token-cache.md §5）
- 并行多候选共享同一前缀、只有尾部不同——既是 3x 探索也是缓存复用
- 泄露的 GPT-5 系统提示词本身就禁 hedging 收尾——祈使句是官方同源解法，不必不好意思下指令
- **机制事实复核入口＝OpenAI Model Release Notes**：上面"四条机制事实"标注"官方文档一手核实"（2026-11-29）但各家悄悄改行为有前科——复用前以当次 release notes 与 API docs 为准，勿凭旧文
- S7 循环卡住先查：trace 是否全 closed（unclosed 视为没跑）→ gaps 是否为空（空则 park + lesson，不是提问）→ decide 是否 logged（无记录的决策视为没做）
