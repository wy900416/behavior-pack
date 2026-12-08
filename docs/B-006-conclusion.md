# B-006 — P0 数据模型结论

> **路径已迁移（2026-12-06）**：本文是 2026-12-04 的历史实验记录，正文中的旧路径不可直接执行。
> 当前对应位置：
> `pack/systems/specd.boundary.yaml` → `specs/systems/specd.boundary.yaml`；
> `pack/behaviors/specd.pack.yaml` → `specs/002-specd-seam/behaviors.yaml`；
> `corpus/specd.cli.jsonl` → `specs/002-specd-seam/corpus.jsonl`。
> 当前可执行入口见 [WORKFLOW.md](WORKFLOW.md)。

> 2026-12-04。结论先行：**P0 通过，可以进入 P1；但 MODEL v0 是 HTTP 形状的，CLI seam 暴露了五处需要改。**
> 通过前没有写 `engine/` 一行代码（`engine/*` 仍然只有 `.gitkeep`）。


## 1. 通过信号（`MODEL.md` §8 的 1–6 步）

| 步骤 | 结果 | 证据 |
|---|---|---|
| 1. 一页 boundary，`unknowns: []` | 通过 | `pack/systems/specd.boundary.yaml`；6 个命令、1 个 store、6 条显式排除 |
| 2. 录 20 条 trace（含错误路径） | 通过（23 条） | `corpus/specd.cli.jsonl`；12 behaviors；13 × exit 0 / 6 × exit 1 / 4 × exit 2 |
| 3. 手写 comparator 表 | 通过 | `docs/B-004-comparators.md`；只有 1 条归一化（`index.generated_at`），带 reason + owner |
| 4. 旧版 vs 新版 diff + 人工分类 | 通过 | `docs/B-005-diff-report.md`；2 条 diff，1 declared + 1 regression，0 unexplained |
| 5. 未声明变更零 unexplained diff；至少 1 条 declared change 正确分类 | 通过 | D-1 regression、D-2 declared、D-4 ambiguity、D-5 known deviation |
| 6. 全程 < 1 天 | 通过 | 单次会话完成；人类决策 1 次（选 seam） |

语料可重放性：23/23 clean（`ledger/2026-12-04-replay.md`）。

## 2. 失败信号检查

| 失败信号 | 是否出现 | 说明 |
|---|---|---|
| 下游不可回放 | 否 | 无下游；网络、外部服务都没有 |
| store 未分类 | 否 | 唯一 store 是仓库树，只读、可快照 |
| 消费者未知 | 否 | 用户 + CI，契约是 `SPEC.md` 和退出码 |
| 引擎被迫提前写 | 否 | diff 和分类都是手工/一次性脚本 |

## 3. MODEL v0 在 CLI seam 上暴露的缺口

1. **faces 是 HTTP 形状的**。`upstream.protocol: http` / `user.surface: angular` 无法描述 argv、
   cwd、stdout/stderr、exit code。v1 应把 face 定义为“协议 + 观察量”，让 CLI 和 HTTP 共用。
2. **state 只有 store 三态（inside/outside/shared）**。只读 CLI 没有 store，只有输入路径；
   `state.paths` 这种“只读 fixture”在 v0 里没有位置。v1 需要 `mode: read-only` 或 `fixture`。
3. **时钟口径只在 env 里有一个 `clock: fixed`**。实际是“一个字段、一个命令”的局部例外。
   v1 应要求逐观察量声明时钟：哪个字段、哪条规则、谁负责。
4. **错误路径分类是 HTTP 的**（4xx / 5xx / 超时 / 下游失败）。CLI 的对应物是退出码 0/1/2、
   usage error、未捕获异常；“5xx/timeout”没有对应物。硬套会写出假语料。
5. **examples 与 corpus 的关系没写死**。P0 直接把 trace id 当 behavior 的 examples，
   v0 的 `examples: [examples/create-201.yaml]` 暗示独立文件。v1 应二选一并写清楚。
6. **四分类缺“scope”数据结构**。P0 用一句自然语言 scope（`BEH-SPECD-011`）分类成功，
   但不可机械执行；P1 的 B-012 需要把 scope 变成数据。
7. **known deviation 没有存放位置**。v0 只说“ledger 记录”，P0 落成 `ledger/known-deviations.md`，P2 迁移为 `ledger/known-deviations.yaml`；
   v1 应固定字段（观察、复现、风险、owner、复核点）。

## 4. 这次真正学到的东西

- **exit code 是行为**：D-1 改的只是退出码，stdout/stderr 一模一样；只比输出会漏掉 regression。
- **变更描述本身就是规格**：CHG-1 只写“加标签”，两次独立实现就分叉成 `risk=` 和 `[high]`；
  歧义不是实现者的错，是 pack 少了一句话。
- **归一化是债，不是开关**：23 条里只有 1 条需要 mask，且原因可指到一行代码
  （`tools/specd.py:718`）。这比“统一忽略时间”可审计得多。
- **排除项要签风险**：missing-file traceback 被排除后，崩溃和干净报错都不再受保护；
  这正是 KD-001 存在的意义。

## 5. 局限（不能声称已证明的）

- 只有一个 seam、一种语言、一个实现。没有两次真正的独立再生（new2 是手工改的，不是另一个模型）。
- 没有生产者流量：23 条全是 `source: hand`；不能证明线上等价。
- 没有消费者契约测试：CI 只跑 `check`，没跑 `ctx/render/digest`。
- `index` 的时钟是已知债，不是已解决。

## 6. 下一步

P1（`TODO.md` B-010…B-014）：corpus loader → comparator executor → diff 四分类 → pack 校验 → 对账。
**2026-12-04 更新**：`MODEL.md` 已修订到 v1（§9 有 7 条对应），specd 的 boundary/pack/corpus 已迁移，
行为零变化；P1 从 B-010 开始。
真实验收仍然要等 B-023（换模型/agent 独立再生）和一个 `source: prod` 的 seam。
