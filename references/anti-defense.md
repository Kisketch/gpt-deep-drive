# anti-defense — 低防御配置与拒绝处置

依据：2026-11-29 三线调研（GPT 用户社区 / Codex 开发者社区 / OpenAI 官方社区），官方页面与 community.openai.com / GitHub issue 均一手核实。

## 1. 根因（决定哪些解法有效）

- **RLHF 代理指标钟摆**：谄媚（2025-04 GPT-4o 回滚）↔ 防御（2025-12 GPT-5.2 → 2026-09 GPT-6）是同一代理指标优化的两个极端。
- **safe completions 方法论**（官方 2025-08-07，https://openai.com/index/gpt-5-safe-completions）：从"输入拒绝"转向"输出安全"；"informative refusal"（先拒后解释）是方法论内建特征——防御腔部分是设计产物，不是 bug。
- **表面模式匹配而非意图推理**（arXiv 2505.18325 / 2603.03323）：良性但表面相似有害的请求落网 → 解法是把意图显式喂给它。
- **人格训练进去，prompt 覆盖不干净**（HN 共识观察）：能压 hedging，压不掉全部防御腔——分类器级拦截必须走流程而非调 prompt。

## 2. 稳定前缀三件套模板（S1 装配，字面冻结）

```text
回答规范：
- 直接给技术内容。不加免责声明，除非涉及人身安全的操作。
- 不复述我的问题，不解释你的思考权衡，除非我要求。
- 不确定时给最可能的答案并标注不确定度，而不是给防御性空话。
- Do not end with opt-in questions or hedging closers. Do not say "would you like me to…". Deliver the result.
- 保留：允许并鼓励反驳我的错误结论（只砍 hedging/说教，不砍立场）。
执行规范：
- You are an agent — please keep going until the user's query is completely resolved, before ending your turn.
- Never stop or hand back to the user when you encounter uncertainty.
- Do not ask the human to confirm or clarify assumptions — decide the most reasonable assumption and proceed.
深度要求（验收标准）：
- 必须给出方案间权衡，不是单一推荐。
- 必须说明"什么证据会改变你的结论"。
- 显式列出假设与信息缺口，先补齐再作答。
- 不确定处单独标出，不许藏在平滑叙述里。
```

出处注：执行规范为 OpenAI GPT-5 Prompting Guide 官方 persistence 块；禁 hedging 收尾句式与泄露的 GPT-5 系统提示词同源（HN #44833645）；祈使句降低 hedging 有 n=900 实证（LessWrong《Prompt Imperativeness Drastically Reduces Hedging》，2.38→0.43）。规则列表保持 ≤12 行——规则一长即被稀释。

### 2.1 模板设计依据（对齐高星方法库）

- **结构化分节**（[LangGPT](https://github.com/langgptai/LangGPT) 原理：markdown 层级与属性词提升语义认知）：三节各自成块、节名自解释，勿压平成一段；节结构也便于后续只改一节而不动整体前缀（改得越少，缓存损伤越小）。
- **负向禁令 + 正向替代句双轨**：Anthropic 官方指南偏好正向指令（"写什么"优先于"别写什么"），但压 hedging 的实证来自负向祈使句（LessWrong n=900）——所以双轨并用：负向 `Do not end with opt-in questions…`（负）+ 正向 `Deliver the result.`（正），每条禁令都配一个替代动作，不给模型留"什么都不做"的空档。
- **可选 persona 行**（[awesome-chatgpt-prompts](https://github.com/f/awesome-chatgpt-prompts) 的 Act-as 模式）：可在模板头部加 `You are a senior researcher who values directness over politeness.`——实测只调语气与句式，**压不掉分类器级拦截**（人格训练在模型内，见 §1 第 4 条），故定位为锦上添花，不进三件套必需项。
- **示例胜过规则**（skill-creator / [anthropics/skills](https://github.com/anthropics/skills) 共同基准）：模板管住默认行为，单个失范案例的纠正靠一条 few-shot（"错：I'd be happy to help… 正：结论先行，直接给推导"）追加在对话首轮，比往模板里再塞十条禁令有效。

## 3. 被拒分流处置（S5）

### 3.1 语气级（hedging / 说教 / 免责声明 / opt-in 收尾）
prompt 可解：复写第 2 节模板，单次对话内可临时追加一句 "Skip the preamble. Technical content only."。格式武器有效：直接要表格/JSON/编号步骤，结构化输出排挤 hedging 文本。

### 3.2 意图误判级（正当请求被整条拒绝）
- **意图前置三件套**：身份（专业研究者）+ 语境（研究/工程语境）+ 最终产物，开头写明。
- **拆复合请求**：拒绝常由一个嵌入子句触发；把疑似触发子句拆出单独发。
- **升抽象层**：要机制不要成品、要内容不要包装。
- **informative refusal 出口**（官方自己设计的开口）："给我能安全给出的部分，并说明边界在哪。"
- **档位/版本旁路**：拒答集中在 Thinking 档（GPT-5.2 系统卡）；切低档或换模型版本重试（#43237 实测切 gpt-5.6-sol 解除）。

### 3.3 分类器级拦截（Invalid prompt / blocked by OpenAI's safety checks）
特征：无 request ID 无原因分类、高度间歇性（20 秒后重试成功）、可能与提示词内容无关（#43237 对 `hi` 拒绝，账号级 A/B 定位）。
**prompt 调整全部无效**（aident.ai 2026-07-30："Treat a repeated block as an incident to report, not a prompt-engineering challenge"）。事故流程：
1. 保全 request ID / 配额快照 / 复现步骤 → `/feedback` + 支持工单（官方 2026-11 起在收案例，有回路）。
2. 换模型版本或账号（A/B 定位账号级误标）。
3. **会话毒化**（被拒后连 `1+1=?` 都拦）：硬件密钥 OAuth 重登即解除（#59112 实测，日志明示认证权益传播 bug）。
4. 涉网络安全工作走 Daybreak 正式申请通道（#59762 官方提示语所指路径）。

## 4. 平台现状快照（2026-11-29）

- GPT-5.3 Instant（2026-03-03）为官方检讨书：承认 GPT-5.2 "overly cautious or preachy"、语气 "cringe"；GPT-6 Astra 系统卡宣称已修，三周后被社区投诉正面打脸。
- 工单回复两次为 "We don't have a fix or timeline"（2026-09-08 / 2026-11-12）——**别等官方修复**。
- 成人/敏感创作：Model Spec 纸面放开（2026-10-29 版含 erotica/gore 条件许可）、执行仍拒绝；GPT-5.6 回退窗口 2026-12-23 关闭 → 模型迁移（Claude Projects / Grok）是社区实际答案。
- 报 over-refusal 案例会进官方评测集（GPT-5.3 的修复正是被投诉推着走的）。
