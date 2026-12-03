# 数据模型（v0）

目标是让"同 input → 同 output"成为一个**可判定**的断言。下面所有结构都是可版本化的数据，不是散文。

## 0. 术语

| 术语 | 含义 |
|---|---|
| 行为包（pack） | 一个可再生单元：behaviors + 例子 + 不变量 + 比较器 + 状态/环境引用 |
| 边界声明（boundary） | 每系统一份：三个面、排除项、状态映射、环境、comparator |
| 语料（corpus） | 录制/构造的 trace，每条是一个完整 input tuple + 期望 output |
| 比较器（comparator） | 某个观察量的等价模式与规则 |
| 冻结测试套件 | 某行为版本生成并签入的测试，作为回归判据 |
| 再生 | 从 pack 生成实现；N 版本再生用于检测歧义 |

## 1. 系统边界声明

`pack/systems/orders.boundary.yaml`：

```yaml
system: orders
owner: order-platform
version: 3
declared_at: 2026-12-03

faces:
  upstream:
    - protocol: http
      operations: ["GET /api/orders", "GET /api/orders/{id}", "POST /api/orders"]
      auth: bearer
  user:
    - surface: angular
      screens: ["/orders", "/orders/{id}"]
      states: [empty, loading, error, populated]
  downstream:
    - name: payment-svc
      kind: http
      contract: contracts/payment@2
    - name: inventory-db
      kind: sql
      contract: contracts/inventory@5
      shared: true
    - name: orders.created
      kind: kafka
      contract: contracts/events/orders.created@1

exclude:                       # 未声明 = 不受保护；排除必须显式
  - what: /admin/**
    why: internal ops only, no external consumer
    risk_owner: order-platform
  - what: /v1/orders
    why: deprecated; 2 consumers migrating
    risk_owner: order-platform
    until: 2027-03

state:
  orders-db:
    mode: inside               # 快照进 input，删除后可从快照重建
    snapshot: pg_dump --table=orders
    reset: truncate
  inventory-db:
    mode: shared               # 两边都读写；必须有跨系统契约
    contract: contracts/inventory@5
    note: never regenerate both sides at once
  redis-cache:
    mode: outside              # 别人的状态：回放请求/响应
    replay: vcr/cache

env:
  clock: fixed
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
  - path: response.body.order.id
    mode: membership
    rule: uuid
  - path: effects.kafka.orders.created
    mode: sequence

unknowns: []                   # 非空则不得声称等价
```

**硬规则**

- 每个被系统触碰的 store 必须在 `state` 里分类；未分类 → block。
- `inside` 必须能 snapshot + reset；做不到就改成 `outside` 或先补能力。
- `outside` 必须能 replay + 有契约；做不到，等价测试会 flaky。
- `shared` 必须有跨系统契约，且两边不能同时再生。
- 声明要和实际面对账：实际存在但未声明（且不在 exclude）→ block；声明了但无流量 → warn。
- 改一条归属或排除项 = 行为包变更，走显式 diff。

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
    examples: [examples/create-201.yaml]
    invariants: [one-event-per-order, order-id-unique]
    comparators: [response.status, effects.kafka.orders.created]
    since: 7

  - id: BEH-ORDERS-002
    title: reject an empty cart
    given: an empty cart
    when: POST /api/orders
    then: 400 with code EMPTY_CART; no event
    examples: [examples/create-empty.yaml]
    invariants: [no-event-on-error]
    comparators: [response.status, response.body.code, effects.kafka.orders.created]
    since: 7
```

**规则**

- behavior id 稳定、永不复用；删除行为要显式标注 `deprecated` 和替代者。
- 每个 behavior 至少一个可执行例子；例子必须能在语料里重放。
- `since` 是引入该行为的行为包版本；测试和语料按它冻结。
- 行为包版本在 behavior/例子/不变量/comparator/state/env 任一变化时递增。

## 3. 语料条目

`corpus/orders.create.jsonl`，一行一条：

```json
{"id":"TR-0001","behavior":"BEH-ORDERS-001","boundary":"orders@3",
 "inbound":{"method":"POST","path":"/api/orders","headers":{"auth":"..."},"body":{"cart":[]}},
 "downstream":[{"name":"inventory-db","request":"SELECT ...","response":"fixtures/inv-001"}],
 "state":{"orders-db":"snapshots/empty","inventory-db":"fixtures/inv-001","redis-cache":"vcr/cache/001"},
 "env":{"clock":"2026-01-01T00:00:00Z","seed":42,"flags":{"orders-v2":"on"}},
 "outbound":{"status":201,"body":{"id":"<uuid>","created_at":"<ts>"}},
 "effects":[{"kind":"kafka","topic":"orders.created","payload":{"id":"<uuid>"}}],
 "source":"prod","sanitized":true,"captured_at":"2026-11-30T10:00:00Z"}
```

**规则**

- 一条语料 = 一个完整 input tuple；缺 state 或 env 的条目不可用。
- `source` 是 `prod` / `test` / `hand`；`prod` 必须 `sanitized: true`。
- 有状态行为用 trace（多条首尾相接），不是散装请求。
- 语料是回归判据，冻结；新增语料不改旧条目。

## 4. 比较器与 diff 分类

| 模式 | 适用 | 规则示例 |
|---|---|---|
| exact | 状态码、错误码、schema 字段 | 必须相等 |
| normalized | 时间戳、UUID、顺序、浮点 | 掩码后相等 |
| invariant | 唯一性、总和、引用完整性 | 谓词成立 |
| membership | 允许的合法变化 | 任意 6 位 base62 / 任意 UUID |
| distributional | 延迟、采样 | p99 < 200ms |
| sequence | 事件顺序、幂等 | 顺序一致 / 重复调用只产生一次副作用 |

diff 分类（只允许这四类）：

| 类 | 判定 | 动作 |
|---|---|---|
| regression | 不在本次声明变更范围内的行为差异 | block |
| declared change | behavior id 在变更 scope 内，且差异符合预期 | 更新 pack/测试/语料 |
| ambiguity | 独立再生之间不一致 | 开一个 behavior 问题，收敛后更新 pack |
| known deviation | 旧 bug，明确选择保留 | ledger 记录 + 到期复核 |

## 5. 冻结测试与变更协议

一条测试记录：

```json
{"test":"test_create_order_201","behavior":"BEH-ORDERS-001","pack":"orders/create@7",
 "suite":"tests/frozen/orders.create@7","oracle":"pack","generator":"agent-b",
 "frozen_at":"2026-12-03T09:00:00Z"}
```

**规则**

- 测试从 pack 生成，生成器**不读实现**；换 agent/模型生成，避免自我确认。
- 测试按 `pack@version` 冻结并签入；不运行时现生成（否则预期会被悄悄改掉）。
- 改测试必须由行为包 diff 授权；行为没变而测试变了 = 削弱判据 → block。
- 变更分类决定旧测试的预期：

| 变更 | 旧测试 | 新测试 | 语料 |
|---|---|---|---|
| 重构 | 100% 保持通过 | 可选 | 零 diff |
| 增量 | 全绿 | 覆盖新行为 | 旧部分零 diff |
| 行为变更 | 只有声明过的 behavior 允许失败 | 更新对应测试 | 只允许声明范围内 diff |
| 破坏性 | 消费者契约 + 迁移 | 更新 | 显式列出 |

## 6. 再生与歧义

- 同一 `pack@version` 用不同 agent/模型各生成一次实现。
- 在语料上跑差分；分叉处 = pack 歧义，不是"谁对谁错"。
- 歧义率 = 分叉行为数 / 已声明行为数。
- 再生实现必须能"删掉再从 pack 重建"，否则不算可再生。

## 7. 版本与证据链

- `boundary@version`、`pack@version`、`frozen suite`、`corpus snapshot` 四者互相引用。
- 任何 pack 变更产出新的 `pack@version` 和新的冻结套件；旧套件保留用于审计。
- 等价运行记录（谁跑的、什么 commit、哪些语料、结果）写入 `ledger/`，作为"没变"的证据。

## 8. Concierge 验证（写引擎之前做）

1. 选一个 seam，填一页 boundary（`unknowns: []`）。
2. 录 20 条 trace（含错误路径）。
3. 手写 comparator 表（先别写代码）。
4. 拿旧版和新版跑 diff，人工分类四类。
5. 通过标准：未声明变更的行为零 unexplained diff；至少一条 `declared change` 被正确分类；全程 < 1 天。
6. 失败信号：下游不可回放、store 未分类、消费者未知 → 先修声明/录制，不要写引擎。
