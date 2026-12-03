# B-001 — 首个 seam 选择

> 状态：**待 owner 确认**（2026-12-03）
> 判据来源：`TODO.md` B-001；补充条件来自 `GOAL.md` 不变量 1–2 与 `MODEL.md` §1 硬规则。
> 本文件只记录选择依据，不是 boundary 声明；boundary 由 owner 签字后才生效。

## 0. 为什么需要这一步

`GOAL.md` 要求先证明“边界 → 语料 → 比较器 → diff”能手工跑通（`MODEL.md` §8），
再写引擎。首个 seam 决定这次验证是否便宜、是否有人负责、是否有可回放的输入。
选错 seam 的代价不是写错代码，而是把“方法没验证”误当成“引擎有问题”。

## 1. 判据（8 条，每条 0–2 分，满分 16）

| # | 条件 | 0 分 | 1 分 | 2 分 |
|---|---|---|---|---|
| 1 | 爆炸半径 | 不可逆 / 钱 / 合规 | 需要谨慎，但可回滚 | 本地、只读或纯计算 |
| 2 | 消费者已知且 1–3 个 | 未知或 >3 | 已知但无契约 | 已知且有契约/文档 |
| 3 | 能录输入 | 输入不可重放 | 可构造，但无现成流量 | 有日志/测试/协议可直接录 |
| 4 | 无真实 PII | 含真实个人数据 | 需脱敏才能用 | 合成数据或无数据 |
| 5 | 有人懂业务 | 无人能解释语义 | 只有代码可读 | 有 owner + 合同/规格 |
| 6 | 几天能刻画完 | 数周以上 | 一周量级 | 1–2 天 |
| 7 | owner 明确且愿签 | 无 owner | owner 存在但未确认 | 已确认，愿签 boundary |
| 8 | 状态/下游可快照 | 有不可回放的外部写入 | 部分可回放 | 无状态或无下游 |

第 8 条是不可变量 3 的直接要求：同 input 必须包含状态与下游，否则比较无定义。

## 2. 候选

### A. `specd` CLI（`../specd`）

- 形态：Python 3 单文件 CLI（`tools/specd.py`，1051 行），6 个命令：`check` / `hash` / `ctx` / `render` / `digest` / `index`。
- 消费者：用户（人工审计）、CI（`check` + 示例仓）、后续 agent；均已知。
- 契约：`SPEC.md`（459 行）+ `tools/tests/test_specd.py`（426 行）本身就是行为样本。
- 状态：全部输入输出都在文件系统内（`specs/**/*.slf`），无外部下游。
- 风险点：`index` 使用 `datetime.now()` 生成 `generated_at`（`tools/specd.py:718`），需要时钟注入；
  规模偏大，8 个命令全刻画不太可能“几天完成”。

| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 合计 |
|---|---|---|---|---|---|---|---|---|
| 2 | 2 | 2 | 2 | 2 | 1 | 2 | 2 | **15** |

### B. `internalKnowledge` MCP server（`../default-workspace/enterprise-research-agent/mcp/internal-knowledge`）

- 形态：Node stdio MCP server（`server.mjs`，378 行），8 个工具：`search_docs` / `list_sources` / `fetch_doc` /
  `recent_changes` / `get_doc_owner` / `list_tools` / `get_tool` / `check_policy`。
- 消费者：`intranet-researcher`、`tool-scout` 两个 agent（`.github/agents/*.md`）。
- 契约：`docs/mcp-contract.md`（270 行，含字段与降级路径 `CONTENT_UNAVAILABLE`）。
- 状态：三个只读 JSON fixture（`data/*.json`），无数据库、无外部下游。
- 风险点：`Date.now()` 参与 freshness 计算（`server.mjs:27`），输出每天漂移，必须注入 clock；
  它本质是 starter kit 里的 mock，不算“遗留系统”，也没有真实流量。

| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 合计 |
|---|---|---|---|---|---|---|---|---|
| 2 | 2 | 2 | 2 | 1 | 2 | 1 | 2 | **14** |

### C. 你指定的真实遗留服务

- 未提供路径/名字，无法评分。
- 若存在，它应优先于 A/B：`GOAL.md` 的验收标志要求“真实遗留 seam”，A/B 只能验证方法，不能满足最终验收。

| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 合计 |
|---|---|---|---|---|---|---|---|---|
| ? | ? | ? | ? | ? | ? | ? | ? | **?** |

## 3. 推荐

**用 B 做 P0 的 concierge 验证，同时把 C 作为下一轮的真实 seam 候选。**

理由：

1. **便宜**：8 个工具、378 行、只读 JSON；目标是一天内走完 `MODEL.md` §8 的 1–5 步，而不是重建产品。
2. **输入可完整重放**：stdio JSON-RPC 请求 + fixture 数据 + 注入时钟，正好覆盖不变量 3 的三个要素。
3. **有现成契约**：`docs/mcp-contract.md` 给出了字段、状态码和降级行为，比较器不用猜。
4. **能暴露真问题**：`Date.now()` 漂移和 `CONTENT_UNAVAILABLE` 降级会逼我们回答“归一化 vs 注入”和
   “错误路径是否算行为”这两个关键口径。

不选 A 的理由：它更“真实”，但 6 个命令 + 459 行规格，P0 会在刻画阶段超时；而且它是移植源，
不适合同时当第一个验证对象。不选 C 的理由：还不知道是哪个系统，无法评分。

## 4. 确认 B 之后的未决项（需人拍板）

- **owner**：谁签 `pack/systems/internal-knowledge.boundary.yaml`？没有 owner 就只能算预演。
- **消费者口径**：agent 的 tool 调用算 upstream 还是 user face？建议：MCP 请求 = upstream，tool 返回给
  agent 的结构化结果 = 观察量，agent 之后的自然语言回答不在边界内。
- **语料来源**：无真实流量，首版 20 条只能 `source: hand`，需接受“P0 不证明线上等价”。
- **时钟**：`Date.now()` 不在边界内可注入；要么改 server（加 `BP_CLOCK`），要么把 `days` 类字段
  声明为 `normalized` 并写明理由。

## 5. 下一步

1. owner 确认 seam（本文件）。
2. 写 `pack/systems/internal-knowledge.boundary.yaml`，要求 `unknowns: []`。
3. 手工录 20 条 trace（happy path / 4xx 等价错误 / 降级 / 空结果 / 分页边界 / 时钟边界）。
4. 手写 comparator 表，跑一次旧版 vs 故意改坏的版本，人工四分类。
