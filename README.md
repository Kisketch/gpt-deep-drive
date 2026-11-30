# gpt-deep-drive

中文 | [English](README_EN.md)

**驱动 GPT 系模型进入「低防御 + Opus 式拓展思考 + 省 token + 高缓存命中」工作模式的 Agent Skill。**

一个自包含的 [Agent Skill](https://github.com/anthropics/skills)（SKILL.md + references + scripts），兼容 ZCode / Claude Code 等 skill 发现机制，也可把 references 里的模板直接当 prompt 工程手册用。

## 它解决什么

| 痛点 | 本 skill 的解法 |
|---|---|
| GPT 防御性过高（过度拒绝 / hedging / 说教 / 免责声明轰炸） | 字面冻结的 system 前缀三件套 + 被拒三级分流处置（语气级 / 意图误判级 prompt 可解，**分类器级拦截按事故处理**，调 prompt 无效） |
| 拓展式思考不如 Claude Opus（秒答浅答、不探索分支） | 分轮工序（探索→选择→执行→CoVe 审计）+ 障碍先行（step-back）+ 3x solutions + self-consistency 裁决——把"思考深度"从模型自觉变成工序规定 |
| 额度爆炸 / 答得浅 | effort 档位经济表（low 档证明类大幅掉分、high 是甜点、max 仅 eval 证明收益时用）+ verbosity/effort 分离 + compaction 阈值 |
| prompt cache 命中率低 | 前缀字面冻结纪律 + 变量后置 + 冻结哨兵脚本 + 24h cache retention + 并行候选共享前缀 |

## 结构

```text
gpt-deep-drive/
├── SKILL.md                      工作流 S1–S7 + 检查点 CP1–CP7 + 快装示例
├── references/
│   ├── anti-defense.md           低防御配置、三件套全文模板、被拒分流处置
│   ├── expansive-thinking.md     分轮制、技术谱系映射（ToT/self-consistency/step-back/CoVe）、失效点
│   ├── independent-thinking-gpt.md  GPT 侧独立思考协议（立场层：反谄媚/反锚定/淘汰理由强制）
│   └── token-cache.md            effort 经济表、缓存前缀纪律、用量诊断五步
└── scripts/
    ├── prefix_freeze.py          字节级前缀冻结哨兵（SHA256，零依赖）
    ├── prompt_guard.py           反防御与反早停引擎（lint / build-payload / triage-output）
    ├── reason_trace.py           推理归档：start/step/done/skip/invalidate/report/gaps
    └── auto_drive.py             主动研究引擎：learn/effort+active_framing/fanout/adjudicate/converge/run
tests/
└── test_suite.py                 零依赖单元测试套（py -3 -I -m unittest discover -s tests -v）
```

## 快速上手

**部署为 skill**（ZCode / Claude Code）：

```bash
cp -r gpt-deep-drive ~/.agents/skills/    # 或 <project>/.agents/skills/
```

**部署后立冻结哨兵**：

```bash
py -3 -I prefix_freeze.py freeze <你的 system 前缀文件>
# 每次 API 调用批量发布前：
py -3 -I prefix_freeze.py check  <你的 system 前缀文件>
```

**API 调用最小骨架**（显式 effort 与 `text.verbosity`——GPT-5.1 起 API 默认 `none`，不传 = 零推理）：

```json
{
  "model": "gpt-5.2",
  "reasoning": { "effort": "high", "context": "all_turns" },
  "text": { "verbosity": "medium" },
  "max_output_tokens": 32000,
  "instructions": "<三件套前缀，字面不变，过 prompt_guard.py lint>",
  "input": [
    { "role": "user", "content": "轮1 探索：先1句说出关键障碍并跑最小特例证伪，再列 3 条正交可行路线（含 1 条非常规），每条写核心思想/阻塞引理/证伪检验/失败模式。此轮禁止给出最终方案。" }
  ]
}
```

后续轮只换 `input` 尾部，前缀与 effort 不动——缓存命中 + 推理跨轮保留。

## 四条机制事实（依据，2026-11-29 核实）

1. **防御性是内建的**：官方 safe completions 方法论自认"模型靠多拒绝显安全"；GPT-5.2 系统卡自曝 Thinking 档因拒答增加致评测降分。
2. **effort 只是 tuning knob**（官方 Reasoning Best Practices 原文）：质量主要来自工序结构而非档位。
3. **verbosity 与 effort 是独立参数**：答案长短与思考深浅分开调。
4. **缓存即前缀**：GPT-6+ 调 effort/工具不破缓存；改前缀一字 = 全量重算；`reasoning.context=all_turns`（GPT-5.6+ 默认）使分轮中间推理跨轮保留。

证据链为 2026-11-29 三线社区调研（GitHub openai/codex issues、community.openai.com、Reddit/HN/中文社区）+ OpenAI 官方文档逐条核实，出处 URL 内嵌于 references 各条目。

## 范围与边界

- 只管"怎么驱动 GPT"：不接管 Claude/Gemini 原生用法与具体领域纪律（领域纪律由调用方的领域/宿主 skill 管辖）；本 skill 领域中立，任何领域通用
- **跨厂商通用版**（GPT/Claude/Gemini 全适用）见姊妹仓库 [llm-deep-drive](https://github.com/Kisketch/llm-deep-drive)
- 平台事实有保质期：档位口径以当次 OpenAI Model Release Notes 为准（官方曾悄悄下调思考时间，见 token-cache.md §5）

## 许可协议

MIT——见 [LICENSE](LICENSE)。

## 版本

- **v1.5.0**（2026-11-30）：反防御与主动推进强化——新增 `scripts/prompt_guard.py`（早停/缓存/bloating 体检、带 `text.verbosity` 与安全检查的 Responses API 载荷生成、自动分诊 `classifier_block` / `intent_refusal` / `passive_stall` / `tone_hedging` / `shallow_shortcut` 并生成旁路帧）；`auto_drive.py` 修复空 trace 假收敛、`effort` 与 `active_framing` 真正注入 `plan` JSON、遇到偷懒自动升档与旁路、遇分类器拦截 exit 4 止损、新增 `--budget` 90% 切换 / 无进展熔断 / `--parallel` / `--handoff`；`reason_trace.py` 改为时间序最新状态并新增 `invalidate`；`prefix_freeze.py` 改字节级哈希；三件套前缀补全科研授权意图与形式化陈述安全阀；新增 `tests/test_suite.py`。
- **v1.4.0**（2026-11-30）：自动研究强化——`auto_drive.py` 加 learn（失败计数→value 修正）/ fanout（K lane 并发）/ effort（按任务自适应档位）/ adjudicate（证据裁决）/ converge（可复算收敛判据）/ run（一键全循环驱动器）；S7 与独立思考协议 §6 同步；SKILL 1.3.0 → 1.4.0
- **v1.3.0**（2026-11-30）：独立思考 + 推理归档 + 自动研究——新增 GPT 侧独立思考协议（立场层）、`reason_trace.py` 推理归档（六态覆盖）、`auto_drive.py` 无需询问的自动定向循环（S7）；description 补 Do NOT 负例；SKILL 工作流 S1–S5 → S1–S7、检查点 CP1–CP5 → CP1–CP7
- **v1.2.0**（2026-11-29）：通用版——去除数学域耦合（示例、验证器与纪律归属表述全部领域中立化），任何领域可用
- **v1.1.0**（2026-11-29）：按 anthropics/skills 规范、DAIR.AI 方法库（ToT/self-consistency/step-back/CoVe）、LangGPT 结构化原则优化；新增冻结哨兵脚本与快装示例
- **v1.0.0**（2026-11-29）：首版，基于三线社区调研 + 官方文档核实
