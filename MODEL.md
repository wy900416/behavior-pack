# 数据模型（v1）

> v1 修订自 v0（2026-12-04），修掉 `docs/B-006-conclusion.md` §3 的 7 处缺口。
> 核心没有变：**行为是资产，代码是构建产物；“同 input → 同 output”必须可判定。**
> v0 → v1 的逐条变更和落地状态见 §9。

## 0. 术语

| 术语 | 含义 |
|---|---|
| 行为包（pack） | 一个可再生单元：behaviors + 例子 + 不变量 + 比较器 + 状态/环境引用 |
| 边界声明（boundary） | 每系统一份：三个面、结果分类、排除项、状态映射、环境、comparator |
| 语料（corpus） | 录制/构造的 trace，每条是一个完整 input tuple + 期望 output |
| 观察量（observable） | 消费者能看到的一个输出面：HTTP status/body、stdout、exit code…… |
| 比较器（comparator） | 某个观察量的等价模式与规则 |
| 结果分类（outcome） | 该 seam 的成功/错误种类；语料必须每类都覆盖 |
| 变更范围（change scope） | 一次变更允许触碰的 behavior 集合，是 diff 分类的输入 |
| 已知偏差（known deviation） | 明确选择保留的旧行为，带 owner 和复核点 |
| 冻结测试套件 | 某行为版本生成并签入的测试，作为回归判据 |
| 再生 | 从 pack 生成实现；N 版本再生用于检测歧义 |

## 1. 系统边界声明

边界是**数据**，不是散文。它回答四个问题：谁进来、消费者看到什么、碰了哪些状态、允许什么差异。

`pack/systems/orders.boundary.yaml`：

```yaml
system: orders
owner: order-platform
version: 3
declared_at: 2026-12-03

faces:
  upstream:
    - protocol: http                      # http / cli / mcp / kafka / ...
      operations: ["GET /api/orders", "POST /api/orders"]
      auth: bearer
  user:
    - surface: angular                    # angular / terminal / api-client / ...
      screens: ["/orders"]
      states: [empty, loading, error, populated]
      observables: [response.status, response.body, response.headers]
  downstream:
    - name: payment-svc
      kind: http
      contract: contracts/payment@2
    - name: inventory-db
      kind: sql
      contract: contracts/inventory@5
      shared: true

outcomes:                                 # 本 seam 的结果分类；语料必须每类至少一条
  success: "2xx"
  invalid-input: "4xx"
  server-error: "5xx"
  timeout: "no response within deadline"
  downstream-failure: "a downstream call fails"

exclude:                                  # 未声明 = 不受保护；排除必须显式
  - what: /admin/**
    why: internal ops only, no external consumer
    risk_owner: order-platform
  - what: /v1/orders
    why: deprecated; 2 consumers migrating
    risk_owner: order-platform
    until: 2027-03

state:                                    # 系统触碰的每个 store 都要在这里出现
  orders-db:
    mode: inside                          # 快照进 input，删除后可从快照重建
    snapshot: pg_dump --table=orders
    reset: truncate
  inventory-db:
    mode: shared                          # 两边都读写；必须有跨系统契约
    contract: contracts/inventory@5
    note: never regenerate both sides at once
  redis-cache:
    mode: outside                         # 别人的状态：回放请求/响应
    replay: vcr/cache

env:
  clock:
    mode: fixed                           # fixed / injectable / real
    value: 2026-01-01T00:00:00Z
  seed: 42
  timezone: UTC
  locale: en
  flags: { orders-v2: "on" }
  deps_lock: lock/deps.lock

comparators:
  - path: response.status
    mode: exact
  - path: response.body.order.created_at
    mode: normalized
    rule: mask-timestamp
    clock: true                           # 该观察量来自时钟，必须有 reason + owner
    reason: the value is a wall-clock timestamp
    owner: order-platform
  - path: response.body.order.id
    mode: membership
    rule: uuid
  - path: response.body.code
    mode: exact
  - path: effects.kafka.orders.created
    mode: sequence

unknowns: []                              # 非空则不得声称等价
```

同样的结构可以描述一个 CLI（`pack/systems/specd.boundary.yaml` 的片段）：

```yaml
faces:
  upstream:
    - protocol: cli
      operations: ["check [FILE|DIR]", "hash FILE", "render FILE --check"]
      auth: none
  user:
    - surface: terminal
      observables: [stdout, stderr, exit_code]
  downstream: []                          # 空列表是合法的
outcomes:
  success: "exit 0"
  blocked: "exit 1"
  usage-error: "exit 2"
state:
  repo-tree:
    mode: read-only                       # 只读输入：不需要 reset，但不能被改写
    paths: "per trace, from the trace's state.paths"
env:
  clock: real
```

**硬规则**

- 每个被触碰的 store / 输入树必须在 `state` 里分类；未分类 → block。
- `inside` 必须能 snapshot + reset；做不到就改成 `outside` 或先补能力。
- `outside` 必须能 replay + 有契约；做不到，等价测试会 flaky。
- `shared` 必须有跨系统契约，且两边不能同时再生。
- `read-only` 的输入必须逐 trace 列出路径，且运行前后字节不变；需要 reset 说明它不是只读。
- **时钟**：`env.clock.mode` 不是 `fixed` 时，每个从时钟读出的观察量都必须在 `comparators` 里
  标 `clock: true`，并给出 `reason` + `owner`；没有这条声明 → block。`fixed` / `injectable`
  的时钟允许 exact 比较。
- **结果分类**：`outcomes` 里的每一类都必须被语料覆盖；语料里出现未声明的 outcome → block。
  没列进 `outcomes` 的错误形态不受保护，是 owner 签下的风险。
- 声明要和实际面对账：实际存在但未声明（且不在 exclude）→ block；声明了但无流量 → warn。
- 改一条归属、排除项或 outcome 分类 = 行为包变更，走显式 diff。

## 2. 行为包

`pack/behaviors/orders.create.pack.yaml`：

```yaml
pack: orders/create
version: 7
boundary: orders@3
owner: order-platform
updated_at: 2026-12-03

behaviors:
  - id: BEH-ORDERS-001
    title: create an order
    given: inventory has the item
    when: POST /api/orders with a valid cart
    then: 201 + order id; exactly one orders.created event
    examples: [TR-0001, TR-0002]          # corpus trace ids，不是独立文件
    invariants: [one-event-per-order, order-id-unique]
    comparators: [response.status, effects.kafka.orders.created]
    since: 7

  - id: BEH-ORDERS-002
    title: reject an empty cart
    given: an empty cart
    when: POST /api/orders
    then: 400 with code EMPTY_CART; no event
    examples: [TR-0003]
    invariants: [no-event-on-error]
    comparators: [response.status, response.body.code, effects.kafka.orders.created]
    since: 7
```

**规则**

- behavior id 稳定、永不复用；删除行为要显式标注 `deprecated` 和 `replaced_by`。
- `examples` 是 corpus 里的 trace id；每个 example 必须能解析到一条 `behavior` 相同的 trace，
  每条 trace 只能属于一个 behavior。不再使用独立的 `examples/*.yaml`。
- `since` 是引入该行为的行为包版本；测试和语料按它冻结。
- 行为包版本在 behavior / 例子 / 不变量 / comparator / state / env / outcomes 任一变化时递增。
- `boundary` 必须指向已存在的 `boundary@version`；指向不存在的版本 → block。

## 3. 语料条目

一条语料 = 一个完整 input tuple。协议决定 `inbound` / `outbound` / `effects` 的字段，
但四件事永远都在：**输入、下游、状态、环境**。

HTTP：

```json
{"id":"TR-0001","behavior":"BEH-ORDERS-001","boundary":"orders@3","outcome":"success",
 "inbound":{"method":"POST","path":"/api/orders","headers":{"auth":"..."},"body":{"cart":[]}},
 "downstream":[{"name":"inventory-db","request":"SELECT ...","response":"fixtures/inv-001"}],
 "state":{"orders-db":"snapshots/empty","inventory-db":"fixtures/inv-001","redis-cache":"vcr/cache/001"},
 "env":{"clock":"2026-01-01T00:00:00Z","seed":42,"flags":{"orders-v2":"on"}},
 "outbound":{"status":201,"body":{"id":"<uuid>","created_at":"<ts>"}},
 "effects":[{"kind":"kafka","topic":"orders.created","payload":{"id":"<uuid>"}}],
 "source":"prod","sanitized":true,"captured_at":"2026-11-30T10:00:00Z"}
```

CLI：

```json
{"id":"TR-0001","behavior":"BEH-SPECD-001","boundary":"specd@1","outcome":"success",
 "inbound":{"argv":["check","corpus/fixtures/url-shortener"],"cwd":"."},
 "downstream":[],
 "state":{"paths":["corpus/fixtures/url-shortener"]},
 "env":{"python":"3.13.5","locale":"en_US.UTF-8","clock":"real"},
 "outbound":{"exit_code":0,"stdout":"checked 1 spec(s), 1 plan(s), 0 change(s): 0 block(s), 0 warning(s)\n","stderr":""},
 "effects":[],
 "source":"hand","sanitized":true,"captured_at":"2026-12-04T00:00:00Z"}
```

**规则**

- 一条语料 = 一个完整 input tuple；缺 `state`、`env` 或 `boundary` 的条目不可用。
- `boundary`、`behavior`、`outcome` 三者必须能对上：behavior 属于该 boundary，outcome 在该
  boundary 的 `outcomes` 里声明。
- `state` 有两种合法形状：store → snapshot 引用（`inside` / `outside` / `shared`），
  或只读 seam 的 `{"paths": [...]}`（对应 boundary 的 `mode: read-only`）。loader 统一成
  `(store, ref)` 对。
- `source` 是 `prod` / `test` / `hand`；`prod` 必须 `sanitized: true`。
- 有状态行为用 trace 序列：同一 `"trace": "<id>"` 的多条按 `"step": 1..n` 首尾相接，
  不是散装请求。
- 语料是回归判据，冻结；新增语料不改旧条目（schema 迁移是一次显式变更，见 §9）。

## 4. 比较器与 diff 分类

| 模式 | 适用 | 规则示例 |
|---|---|---|
| exact | 状态码、错误码、schema 字段、stdout | 必须相等 |
| normalized | 时间戳、UUID、顺序、浮点 | 掩码后相等；必须写 `rule` |
| invariant | 唯一性、总和、引用完整性 | 谓词成立 |
| membership | 允许的合法变化 | 任意 6 位 base62 / 任意 UUID |
| distributional | 延迟、采样 | p99 < 200ms |
| sequence | 事件顺序、幂等 | 顺序一致 / 重复调用只产生一次副作用 |

**比较器规则**

- 默认 exact。任何 normalized / invariant / membership / distributional / sequence 都要给出
  `rule`；任何放宽都要有 `reason` + `owner`（不变量 5）。
- 路径是观察量内部的点分指针，例如 `response.body.order.id`、`stdout`、`effects.0.kind`。
- 来自时钟的观察量必须同时满足两条：`clock: true`、`env.clock.mode` 不是 `fixed` 时不得用 exact。
- 比较顺序固定：exit/status → 主输出 → 诊断输出。先报 diff，再分类；比较器不负责猜原因。

diff 只允许四类：

| 类 | 判定 | 动作 |
|---|---|---|
| regression | diff 的 behavior 不在本次 `change scope` 内，或行为不符合声明 | block |
| declared change | behavior 在 scope 内，差异符合预期，且 change 已接受 | 更新 pack / 测试 / 语料 |
| ambiguity | 独立再生之间不一致 | 开一个 behavior 问题，收敛后更新 pack |
| known deviation | 旧 bug，明确选择保留 | `ledger/known-deviations.yaml` + 到期复核 |

**change scope 是数据**（`changes/CHG-1.yaml`）：

```yaml
change: CHG-1
pack: specd/cli@1
boundary: specd@1
behaviors: [BEH-SPECD-011]     # 只有这些 behavior 允许出现 declared change
reason: add an explicit risk label to digest --risks output
owner: yukun-wang
status: proposed               # proposed / accepted / rejected
declared_at: 2026-12-04
```

- `scope.behaviors` 之外的任何 diff 都是 regression，即使“看起来像”预期变更。
- change 未 `accepted` 时，scope 内的 diff 也只能算 proposed，不能自动更新语料或测试。
- 一次 diff 运行产出一份机器可读记录（谁跑的、什么 commit、每条的 class），写入 `ledger/`。

**known deviation 的固定字段**（`ledger/known-deviations.yaml`，每条）：
`id`、`system`、`symptom`、`repro`、`why_excluded`、`risk`、`owner`、`review_by`，外加生命周期 `status`（open/closed）。
缺任一字段 → 视为未记录，不得引用。

## 5. 冻结测试与变更协议

一条测试记录：

```json
{"test":"test_create_order_201","behavior":"BEH-ORDERS-001","pack":"orders/create@7",
 "suite":"tests/frozen/orders.create@7","oracle":"pack","generator":"agent-b",
 "change": null,"frozen_at":"2026-12-03T09:00:00Z"}
```

**规则**

- 测试从 pack 生成，生成器**不读实现**；换 agent/模型生成，避免自我确认。
- 测试按 `pack@version` 冻结并签入；不运行时现生成（否则预期会被悄悄改掉）。
- 改测试必须由行为包 diff 授权：`change` 字段指向 `changes/<id>.yaml`；行为没变而测试变了
  = 削弱判据 → block。
- 变更分类决定旧测试的预期：

| 变更 | 旧测试 | 新测试 | 语料 |
|---|---|---|---|
| 重构 | 100% 保持通过 | 可选 | 零 diff |
| 增量 | 全绿 | 覆盖新行为 | 旧部分零 diff |
| 行为变更 | 只有 scope 内的 behavior 允许失败 | 更新对应测试 | 只允许 scope 内 diff |
| 破坏性 | 消费者契约 + 迁移 | 更新 | 显式列出 |

## 6. 再生与歧义

- 同一 `pack@version` 用不同 agent/模型各生成一次实现。
- 在语料上跑差分；分叉处 = pack 歧义，不是“谁对谁错”。
- 歧义率 = 分叉行为数 / 已声明行为数。
- 再生实现必须能“删掉再从 pack 重建”，否则不算可再生。

## 7. 版本与证据链

- `boundary@version`、`pack@version`、`frozen suite`、`corpus snapshot` 四者互相引用。
- 任何 pack 变更产出新的 `pack@version` 和新的冻结套件；旧套件保留用于审计。
- 等价运行记录（谁跑的、什么 commit、哪些语料、结果）写入 `ledger/`，作为“没变”的证据；
  机器可读的 diff 记录也要入库，而不只是报告里的引用。

## 8. Concierge 验证（写引擎之前做）

1. 选一个 seam，填一页 boundary：三个面、`outcomes`、`state`、`env`、comparators，`unknowns: []`。
2. 录 20 条 trace，覆盖 `outcomes` 的每一类（不只是 happy path）。
3. 手写 comparator 表：每个观察量有 mode + rule；所有放宽有 reason + owner；所有时钟观察量
   标 `clock: true`。
4. 定义一个 change scope，拿旧版和新版跑 diff，人工四分类。
5. 通过标准：scope 外零 unexplained diff；至少一条 `declared change` 被正确分类；全程 < 1 天。
6. 失败信号：下游不可回放、store 未分类、消费者未知、`outcomes` 有类无覆盖 → 先修声明/录制，
   不要写引擎。

## 9. v0 → v1 迁移

| # | v0 的问题 | v1 的修法 | 落地状态 |
|---|---|---|---|
| 1 | faces 是 HTTP+浏览器形状 | face 只声明 `protocol` / `surface` / `observables` / `operations`；CLI 用 `stdout, stderr, exit_code` | 已落地（`specd.boundary.yaml`） |
| 2 | state 只有 inside / outside / shared | 增加 `read-only`：只读输入树，逐 trace 列 `paths`，不 reset | 已落地 |
| 3 | 时钟只有 `env.clock: fixed` | 时钟观察量必须 `clock: true` + reason + owner；非 fixed 时钟禁止 exact | 已落地（C-04） |
| 4 | 错误分类写死 4xx/5xx/timeout | 每个 boundary 自己声明 `outcomes`；语料必须覆盖每一类 | 已落地（success / blocked / usage-error） |
| 5 | examples 指向独立 YAML，与 corpus 脱节 | `examples` 就是 corpus trace id；双向校验 | 已落地 |
| 6 | 四分类缺 scope 数据结构 | `changes/<id>.yaml` 的 `behaviors` 列表是分类依据；未接受的 change 不能更新语料 | 结构已定，B-012 实现 |
| 7 | known deviation 没有固定位置/字段 | `ledger/known-deviations.yaml` + 8 个必填字段 | 已落地（KD-001，B-024） |

**破坏性变更**：语料新增必填 `outcome`；`state` 允许 `{"paths": [...]}` 形状；`outbound.exit`
统一为 `outbound.exit_code`；pack 的 `examples` 从文件路径改为 trace id。现有 `specd/cli@1` 与 23 条语料已按 v1 迁移，
行为本身零变化（见 `ledger/2026-12-04-replay.md` 与迁移后的重放记录）。
