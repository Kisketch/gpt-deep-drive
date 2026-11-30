---
name: gpt-deep-drive
description: >-
  Drive GPT-family models into low-defense, Opus-style expansive thinking with high cache hits.
  Use when configuring GPT system prompts or effort/verbosity tiers, or when answers turn
  shallow, hedged, or refused. Do NOT use for Claude/Gemini native driving, or for
  domain-subject decisions owned by the caller's domain skill.
version: 1.4.0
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
    ├── prefix_freeze.py             前缀冻结哨兵（Load when: S1/S4，CP2 机械化）
    ├── reason_trace.py              推理归档：试了什么/什么成了/什么没试（Load when: S3/S4/S6/S7）
    └── auto_drive.py                自动定向：candidates/decide/log-decision（Load when: S7）
```

## 四条机制事实（2026-11-29 三线调研 + 官方文档一手核实）

1. **防御性是内建的**：官方 safe completions 方法论自认"模型靠多拒绝显安全"，GPT-5.2 系统卡自曝 Thinking 档因拒答增加致评测降分。处置必须分流：hedging/说教类 prompt 可解；**分类器级拦截（Invalid prompt / blocked by safety checks）prompt 无效**，按事故处理。
2. **effort 只是 tuning knob**（官方 Reasoning Best Practices 原文）：质量主要来自工序结构而非档位；GPT-5.1 起 API `reasoning.effort` **默认 none——不显式设档 = 零推理**。
3. **verbosity 与 effort 是两个独立参数**：答案长短调 verbosity，思考深浅调 effort，勿互相误调。
4. **缓存即前缀**：GPT-6+ 调 effort/工具不破缓存；改 system prompt 字面必破缓存；`reasoning.context=all_turns`（GPT-5.6+ 默认）使分轮中间推理跨轮保留。

## 独立思考协议（立场层，S3 每轮前加载）

GPT 是 tool 型风格（直奔首解）+ adaptive 捷径（有空档就跳过探索），所以立场必须写进 prompt：
obstacle-first（先说关键障碍再动手）→ Explore 3 条路线（含 1 条非常规，禁给最终方案）
→ Select（每条淘汰写具体原因）→ Execute（关键步骤回查前提）→ Audit（CoVe：验证问题独立可答、
盲答、交叉核对、修订清单）。永远不谄媚：挑战假设、直说分歧、每个认同都要有证据。
方向错了丢弃重做不修补；同一失败原因第二次换策略，第三次放弃并记 lesson。
Load when: S3 任何一轮之前，或出现顺从/浅答/锚定时 → references/independent-thinking-gpt.md

## 工作流程

1. **S1 装配稳定前缀（一次性）**：system prompt = 反 hedging 祈使句 + persistence 块 + 深度验收标准三件套，**字面冻结**——此后任何请求不改前缀一字（缓存命中的前提）；保留反驳权（只砍 hedging/说教，不砍立场——防御性过高与有立场的深思考是同一枚硬币的两面）。冻结后运行 `python -I scripts/prefix_freeze.py freeze <prefix-file>` 立哨兵。
   Load when: 取三件套模板与设计依据 → references/anti-defense.md
2. **S2 显式定档**：按任务类型查 effort 对照表并**显式传参**（Auto/默认档视为未配置——因为 adaptive 判定过激，会把"要不要深想"的决定权交还给它）；预留 ≥25k tokens；要长答案调 verbosity 不动 effort；GPT-5 代 high 以上加档收益递减——省下的预算投并行候选与外部验证，不投 max。
   Load when: 查档位经济表 → references/token-cache.md
3. **S3 分轮推进**：先加载独立思考协议（本文件上一节），再进入探索（3 条路线含 1 条非常规，禁给最终方案）→ 选择（淘汰理由）→ 执行 → 审计（CoVe 四步）；单轮版用"障碍先行"（step-back）；代码任务用 3x solutions（紧 spec + 3 方案，方向错丢弃重做）；**执行轮 prompt 内禁留"先沟通计划再执行"类指令**（官方警告：致早停）。每轮开 trace（`reason_trace.py start --kind explore/select/execute/audit`）、关键步骤记 step、轮末 close（done 带证据 + lesson / skip 带理由）；无 closed trace 的一轮视为没跑。
   Load when: 进入攻关/长程任务 → references/expansive-thinking.md；立场层 → references/independent-thinking-gpt.md；归档 → scripts/reason_trace.py
4. **S4 用量、缓存与覆盖校验**：查 reasoning token 报告是否非零、缓存命中率、会话 >20 轮即 compaction/落盘；疑似变浅跑 gpt-5-mini 同题对照；发布前跑 `python -I scripts/prefix_freeze.py check <prefix-file>`。覆盖校验：`reason_trace.py report --task T`——成功/失败/部分/跳过/未开始六态一行一 scope，无静默缺口；`gaps` 输出即下轮定向输入。
   Load when: 查诊断五步 → references/token-cache.md；覆盖与缺口 → scripts/reason_trace.py
5. **S5 被拒分流**：语气级 → 祈使句模板复写；意图误判级 → 意图前置 / 拆复合请求 / 升抽象层 / "给我能安全给出的部分+边界"；分类器级 → **停止一切 prompt 调整**，保全 request ID 走工单，换模型版本/账号，会话毒化用硬件密钥重登。
   Load when: 取分流处置 → references/anti-defense.md
6. **S6 推理归档纪律（哪里做了、哪里没做、成功与否全记录）**：S3 每轮、每次 checker/测试运行、每个候选尝试都走 `reason_trace.py start/step/done/skip`；`done` 必须带证据，失败/部分必须带一句话 lesson，`skip` 必须带理由；assumption 走三件套（assumption/because/would-change-if）。`report` 是覆盖正本，`gaps`（FAILED/PARTIAL/UNFINISHED/SKIPPED/NOT-STARTED）是自动定向的唯一输入——未进档案的缺口视为不存在。
   Load when: 归档读写 → scripts/reason_trace.py（命令与退出码见仓库 README）
7. **S7 自动研究循环（强化学习版：LEARN + 并发扇出 + effort 自适应 + 收敛裁判 + 一键驱动）**：缺信息不问用户——走 assumption 协议（定假设→记录→继续）；候选为空不问用户——记 lesson + park（exit 3），继续下一项。首选一键驱动：`auto_drive.py run --task T --tasks A.json [--rounds N] [--lanes K] [--kind K] [--execute CMD]`（learn→gaps→candidates→decide→fanout→effort→execute→adjudicate→log→converge，循环到收敛/park/轮数用尽）。手动模式：LEARN（`learn` 把失败次数 + lesson 变成 value 修正）→ GAPS → CANDIDATES（带 `--learned`）→ DECIDE（`--fanout K` 并发 lane）→ FANOUT → EFFORT（`effort --kind K` 按任务定档：失败升档+换 framing，两连成功降档省额度）→ EXECUTE（每 lane 一轮 S3 四轮制；effort 档位来自 EFFORT 输出，禁手动拍脑袋）→ ADJUDICATE（证据裁决 WIN/CONTINUE/LOSE/DISCARD；输 lane 的 lesson 回灌下轮 LEARN）→ TRACE → CONVERGE（`converge --window K`：无缺口+有成功=推进，无 trace=park，否则继续）。adaptive 会跳过 Explore，所以排序与档位都是**程序**不是自觉。停机只认机器停机，永不等用户。
   Load when: 自动定向/学习/档位/裁决/收敛/一键驱动 → scripts/auto_drive.py；协议全文 → references/independent-thinking-gpt.md §4/§6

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
# 5) 每轮配套归档：reason_trace.py start/step/done（见 S6）；S7 自动循环配套 auto_drive.py candidates/decide/log-decision
```

### 检查点

- **CP1** 任何 GPT 调用 effort 显式传参（Auto/默认 none 视为未配置——不设档 = 零推理）
- **CP2** 前缀字面冻结且含三件套，不含日期/变量/轮次状态；冻结哨兵已立（freeze 成功）
- **CP3** 每轮调用有唯一交付物；执行轮无计划沟通仪式（官方：致早停）；探索轮禁给最终方案（防 adaptive 抄近道）
- **CP4** 分类器级拦截未消耗任何 prompt 调整尝试（直接走事故流程——调 prompt 对分类器无效）
- **CP5** 长会话中间结论已落盘或 compaction（防 Lost in the Middle）
- **CP6** 每一轮/每次 checker 运行都有 closed trace（成功带证据，失败带 lesson，跳过带理由）；report 无静默缺口
- **CP7** S7 循环中零用户提问（assumption 协议 + exit 3 park 覆盖全部缺信息/空候选分支）；每次 DECIDE 有 log-decision 记录；effort 档位来自 `effort` 子命令输出（禁手动定档）；并发 lane 有 adjudicate 裁决记录；收敛判断可从 trace 复算

## 常见坑速查

- "模型变浅"先查三件事：effort 是否被重置 / reasoning token 报告是否为零 / 是否长会话中段稀释——都不是才怀疑路由问题（诊断五步见 token-cache.md §4）
- UI 与 API 档位**无官方对照表**，关键任务走 API；UI 设置会被重置（平台侧波动细节见 token-cache.md §5）
- 并行多候选共享同一前缀、只有尾部不同——既是 3x 探索也是缓存复用
- 泄露的 GPT-5 系统提示词本身就禁 hedging 收尾——祈使句是官方同源解法，不必不好意思下指令
- **机制事实复核入口＝OpenAI Model Release Notes**：上面"四条机制事实"标注"官方文档一手核实"（2026-11-29）但各家悄悄改行为有前科——复用前以当次 release notes 与 API docs 为准，勿凭旧文
- S7 循环卡住先查：trace 是否全 closed（unclosed 视为没跑）→ gaps 是否为空（空则 park + lesson，不是提问）→ decide 是否 logged（无记录的决策视为没做）
