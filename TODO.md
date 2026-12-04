# TODO — behavior-pack

> 新项目的待办。**Done when** 必须可复现；语句成立才算完成。

## P0 — 先证明数据模型（不写引擎）

- [x] **B-001 选第一个 seam** — 2026-12-04 选 A：`specd` CLI（`docs/B-001-seam-selection.md`）
  条件：低爆炸半径、消费者 1–3 个且已知、能录流量、无真实 PII、有人懂业务、几天能刻画完。
  **Done when:** 一页候选评分（8 个条件）选出一个，并写明为什么不是另外两个。
- [x] **B-002 填 boundary 声明** — `pack/systems/specd.boundary.yaml`，`unknowns: []`，6 个文件已分类/排除
  `pack/systems/<id>.boundary.yaml`：三个面、排除项、状态映射、环境、comparator。
  **Done when:** `unknowns: []`，所有 store 已分类，每个排除项有理由 + risk_owner。
- [x] **B-003 录 20 条 trace** — 23 条，12 behaviors，replay 23/23 clean（`ledger/2026-12-04-replay.md`）
  覆盖 happy path、4xx、5xx/超时、幂等、下游失败。
  **Done when:** `corpus/*.jsonl` 20 条，`sanitized: true`，可重放。
- [x] **B-004 手写 comparator 表** — `docs/B-004-comparators.md`，1 条归一化（`index.generated_at`）带理由与 owner
  **Done when:** 每个观察量有 mode + rule；每条归一化有理由和 owner。
- [x] **B-005 旧版 vs 新版手工 diff + 四分类** — `docs/B-005-diff-report.md`：1 declared + 1 regression + 1 ambiguity + 1 known deviation，0 unexplained
  **Done when:** 未声明行为零 unexplained diff；至少一条 `declared change` 被正确分类。
- [x] **B-006 数据模型结论** — `docs/B-006-conclusion.md`：P0 通过；MODEL v0 对 CLI 有 7 处缺口，进 P1 前先修
  **Done when:** 一页记录通过/失败信号。失败 → 改 `MODEL.md` 再试，不写引擎。

## P0.5 — 模型修订（B-006 的后续）

- [x] **B-007 把 MODEL 修订到 v1** — 2026-12-04：`MODEL.md` §9 的 7 处缺口全部落地；specd 的 boundary/pack/corpus 已迁移，23/23 replay clean
  **Done when:** v1 与现有 `specd` 产物一致；行为零变化。

## P1 — 最小引擎

- [x] **B-010 corpus loader + 校验**（缺 state/env 拒收，prod 未脱敏拒收）— `engine/corpus/loader.py`，`tests/engine/test_corpus_loader.py`（16 tests）
- [x] **B-011 comparator registry 执行器**（exact / normalized / invariant / membership / distribution / sequence）— `engine/compare/registry.py`，28 tests（44 total）
- [x] **B-012 diff 报告 + 四分类**（regression / declared change / ambiguity / known deviation）— `engine/classify/`；change scope 数据 + JSON/Markdown 报告，19 tests
- [x] **B-013 pack/boundary 机械校验**（结构、引用、`unknowns`、store 未分类）— `engine/validate.py` + CLI，17 tests
- [x] **B-014 对账**：实际路由/页面/topic/store vs 声明面 — `engine/reconcile.py` + CLI（扫描 argparse choices、outcome/behavior/store 覆盖），12 tests

**Done when:** 一条命令跑完给定 `pack + corpus`，输出机器可读 diff 报告，退出码区分 clean / regression。
**已达成：** `python3 -m engine.check ...`（23 clean / exit 0），见 `docs/P1-engine.md`。

## P2 — 测试与再生

- [x] **B-020 测试生成器**：从 pack 生成，信息隔离，不读实现；换 agent/模型 — `engine/frozen/generator.py`（模板生成，无模型在环）；11 tests
- [x] **B-021 冻结套件**：绑定 behavior id + `since`；按 `pack@version` 签入 — `tests/frozen/specd.cli@1`，23 cases，23/23 pass
- [x] **B-022 变更协议**：改测试需 pack diff 授权；削弱检测（哈希 / 变异分数）— `engine/frozen/audit.py`：change 授权 + 移除/削弱阻断；8 tests
- [x] **B-023 N 版本再生 + 歧义率** — `engine/regenerate/`：再生 prompt、pairwise diff、歧义率；真实实验（2 个隔离实现者，20 训练/3 留出）：训练 20/20、留出 0/3、歧义率 2/12，见 `docs/B-023-regeneration-experiment.md`
- [x] **B-024 已知偏差 ledger** + 到期复核 — `ledger/known-deviations.yaml` + `engine/known.py`（到期检查，7 tests）

**Done when:** 一个 seam 上能演示三种情况：重构（旧测试全绿）、增量（新测试过、旧零 diff）、行为变更（只声明内失败）。
**已达成：** `tests/engine/test_p2_scenarios.py`；增量场景用临时 `pack@2`。

## P3 — 体验与产品化

- [ ] **B-030 CLI**：`bp check` / `bp diff` / `bp regen` / `bp accept`
- [ ] **B-031 指标**：human minutes、diff noise、flaky、ambiguity、mutation score
- [ ] **B-032 app**（Copilot SDK 或薄壳）：只在 loop 验证后做

## 阻塞项（需要人拍板）

- 遗留系统 owner 是谁；没有 owner 能否声明
- 语料来源与脱敏责任人
- UI 等价口径：语义 DOM 还是视觉 diff
- 异步顺序口径：sequence 还是 multiset
- 已知 bug 保留策略
- 测试削弱检测方式
- Copilot SDK 锁定 vs model-agnostic worker
- shared state 两系统协调再生

## 不做

- 不在 specd 核心上扩展 `validate → demote`
- 不先写 app/UI
- 不先写再生引擎
