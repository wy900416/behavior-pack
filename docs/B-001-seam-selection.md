# B-001 — 首个 seam 选择

> **路径已迁移（2026-12-06）**：本文是 2026-12-04 的历史实验记录，正文中的旧路径不可直接执行。
> 当前对应位置：
> `pack/systems/specd.boundary.yaml` → `specs/systems/specd.boundary.yaml`；
> `pack/behaviors/specd.pack.yaml` → `specs/002-specd-seam/behaviors.yaml`；
> `corpus/specd.cli.jsonl` → `specs/002-specd-seam/corpus.jsonl`。
> 当前可执行入口见 [WORKFLOW.md](WORKFLOW.md)。

> 状态：**已选 A：`specd` CLI**（2026-12-04，用户拍板）
> 2026-12-04 更新：specd 已 vendored 到 `legacy/specd/specd.py`；下文 `../specd` 是当时的路径。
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

## 3. 决定（2026-12-04）

**选 A：`specd` CLI。** 用户拍板，接受“6 个命令、P0 更重”的代价。

理由：

1. **真实系统 + owner 明确**：`../specd` 有 git 历史与 local identity，比 starter-kit mock 更接近
   `GOAL.md` 的最终验收标志“真实遗留 seam”。
2. **输入可闭合**：纯文件系统、无外部下游、无网络；state 可以整目录快照，不变量 3 最容易做到。
3. **契约与语料现成**：`SPEC.md`（459 行）+ `tools/tests/test_specd.py`（426 行）本身就是行为样本。
4. **恰好暴露归一化口径**：已知的非确定性只有 `index.generated_at`（`tools/specd.py:718`）一处，
   正好用来检验“默认 exact、归一化必须逐条例外”的规则。

为什么不选 B：`internalKnowledge` 是 starter kit 的 mock，没有 owner、没有真实流量；它能验证工具链，
但不能满足“边界由 owner 声明”，也不能支撑 `GOAL.md` 的验收标志。

为什么不选 C：没有提供具体系统，无法评分；等真实遗留服务进来后再单独跑一次 B-001。

## 4. 选定 A 之后的未决项

- **owner 签字**：boundary 的 owner 写 `yukun-wang`（`../specd` 的 local git identity），
  由用户在首次 diff 报告上确认。
- **命令范围**：6 个命令全进 boundary。P0 语料优先覆盖 `check` / `hash` / `render` / `digest`，
  `ctx` / `index` 只做少量，避免 P0 被输出格式细节拖长。
- **`index.generated_at`**：specd 不接受时钟注入（`datetime.now(timezone.utc)`）。P0 把它声明为
  `normalized` / `mask-timestamp`，理由和 owner 写进 comparator 表；这是明确的技术债，不隐藏。
- **provenance 路径**：`render` / `ctx` 的 `source=` 取决于最近的 `.git` 或 `specs/` 祖先。
  语料固定 `cwd` = 本仓库根，fixture 放在 `corpus/fixtures/` 下，路径才可重放。

## 5. 下一步

1. 写 `pack/systems/specd.boundary.yaml`，要求 `unknowns: []`、每个 store 已分类。
2. 复制 `examples/url-shortener` 为 `corpus/fixtures/url-shortener/`，补 3 个错误 fixture。
3. 录 20 条 trace（happy path、4 类错误、空 root、stale view、digest 有/无 baseline、index 时钟）。
4. 手写 comparator 表，跑一次旧版 vs 故意改坏的版本，人工四分类。
