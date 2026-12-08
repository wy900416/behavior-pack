# P2 — 测试、冻结、审计与歧义

> 2026-12-04。B-020…B-024 的入口与边界。`engine/regenerate` 现在有再生 prompt 和歧义测量，
> 但还没有“自动跑一个模型把实现写出来”的流水线。


> (2026-12-07) Current suite is `specd.cli@6` (25 cases, pack@6); @1–@5 remain for audit.
> The temporary increment example below now uses `TR-0026`, because the real `TR-0025` is the reordered hash trace.

> (2026-12-06) Historical: paths and commands in this report predate the merged feature layout. Current locations are `specs/systems/<system>.boundary.yaml` and `specs/<feature>/behaviors.yaml` / `specs/<feature>/corpus.jsonl`.

## 1. 冻结套件

一个 suite 是一组数据，不是测试代码：

```text
tests/frozen/specd.cli@1/
  manifest.json     suite id、pack/boundary、生成器、created_at、每个文件的 sha256、suite_hash
  boundary.json     boundary 快照
  pack.json         pack 快照
  cases.json        behavior → trace 的用例选择（每条绑定 since）
  corpus.jsonl      trace 快照（期望输出）
```

生成（只读 boundary/pack/corpus，**不读实现**）：

```bash
python3 -m engine.frozen generate \
  --boundary specs/systems/specd.boundary.yaml \
  --pack specs/002-specd-seam/behaviors.yaml \
  --corpus specs/002-specd-seam/corpus.jsonl \
  --out tests/frozen/specd.cli@1
```

运行：

```bash
python3 -m engine.frozen run tests/frozen/specd.cli@1 \
  --source legacy/specd/specd.py
# suite specd.cli@1: 23/23 case(s) pass
```

完整性：改任何快照文件都会在 `load_suite` 阶段因 sha256 不匹配而失败；`suite_hash` 由
`suite/pack/boundary/generator/files` 计算，不包含 `created_at`，所以同一输入重新冻结得到同一个 hash。

当前签入的 suite：
- `tests/frozen/specd.cli@1`：pack@1，23 cases，23/23 pass（保留作审计/历史）。
- `tests/frozen/specd.cli@2`：pack@2，23 cases，23/23 pass（保留作审计/历史）。
- `tests/frozen/specd.cli@3`：pack@3，24 cases，24/24 pass（保留）。
- `tests/frozen/specd.cli@4`：pack@4，24 cases，24/24 pass（保留）。
- `tests/frozen/specd.cli@5`：pack@5，25 cases，25/25 pass（保留，pre-bundle）。
- `tests/frozen/specd.cli@6`：pack@6，25 cases，25/25 pass（当前）。

## 2. 变更审计（B-022）

```bash
python3 -m engine.frozen audit <old-suite> <new-suite> --change changes/CHG-1.yaml
```

审计规则：

- 用例被移除 → **block**（削弱）。
- 任一 comparator 被移除或改动 → **block**（需要新 suite 版本 + 人工评审）。
- 期望输出 / 用例集合 / pack 内 behavior 定义变化 → 记入 `changed_behaviors`。
- `changed_behaviors` 必须被一个 `status: accepted` 的 change 覆盖；否则 block。
- 新增用例是 warning，但仍要求授权。
- pack 或 boundary id 变化时，`change.pack` / `change.boundary` 必须指向新的 id。

`changes/CHG-1.yaml` 目前是 `proposed`；把它当授权用会被审计拒绝。这是有意的。
`changes/CHG-2.yaml` 是 `accepted`，用于 pack@1 → pack@2 的三处格式补齐：

```bash
python3 -m engine.frozen audit tests/frozen/specd.cli@1 tests/frozen/specd.cli@2 \
  --change changes/CHG-2.yaml
# audit: 3 changed behavior(s), 0 comparator change(s), 0 error(s)
```

`changes/CHG-3.yaml` 是 `accepted`，用于 pack@2 → pack@3 的 `title` 标签和多 map card 用例：

```bash
python3 -m engine.frozen audit tests/frozen/specd.cli@2 tests/frozen/specd.cli@3 \
  --change changes/CHG-3.yaml
# warning: case TR-0024 (BEH-SPECD-005) was added
# audit: 2 changed behavior(s), 0 comparator change(s), 0 error(s)
```

`changes/CHG-4.yaml` 是 `accepted`，用于 pack@3 → pack@4 的空 `non-goals` 规则：

```bash
python3 -m engine.frozen audit tests/frozen/specd.cli@3 tests/frozen/specd.cli@4 \
  --change changes/CHG-4.yaml
# audit: 1 changed behavior(s), 0 comparator change(s), 0 error(s)
```

## 3. 已知偏差与到期复核（B-024）

`ledger/known-deviations.yaml` 是唯一来源；每条固定字段：
`id / system / symptom / repro / why_excluded / risk / owner / review_by / status`。

```bash
python3 -m engine.known ledger/known-deviations.yaml --today 2027-02-01
# DUE   KD-001 ...
# exit 1
```

## 4. 歧义率（B-023）

给定一个 suite 和 N 个实现，成对比较：

```bash
python3 -m engine.regenerate \
  --suite tests/frozen/specd.cli@1 \
  --impl old=legacy/specd/specd.py \
  --impl risk=/tmp/bp-risk.py \
  --root .
```

输出：分叉的 case、behavior、`ambiguity_rate = 分叉 behavior 数 / 已声明 behavior 数`。
分叉不是“谁对谁错”，是一个 pack 问题。

再生 prompt（给外部 agent/model 用，不包含旧实现路径）：

```bash
python3 -m engine.regenerate.prompt \
  --boundary specs/systems/specd.boundary.yaml \
  --pack specs/002-specd-seam/behaviors.yaml \
  --corpus specs/002-specd-seam/corpus.jsonl \
  --out /tmp/regen-prompt.md
```

## 5. 三种验收场景

`tests/engine/test_p2_scenarios.py`：

| 场景 | 做法 | 结果 |
|---|---|---|
| 重构 | 把内部函数 `canon` 改名 | 旧 suite 23/23 全绿 |
| 增量 | 临时 `pack@2` 加一条 `TR-0025`（`check` 目录错误） | 旧 suite 全绿；新 suite 24/24；旧语料行零变化；审计无 error |
| 行为变更 | 实现改成 `risk=high` 标签 | 只有 `TR-0021` / `BEH-SPECD-011` 失败；分类为 declared change |

增量场景的 `pack@2` 只在测试里临时生成，没有签入仓库；真正的 `tests/frozen/specd.cli@4` 来自 pack@3 的格式补齐、多 map 用例和 pack@4 的空 non-goals 规则。

## 6. 限制

- **没有跨模型再生**：B-023 的两个实现者是同 model、独立上下文；不是跨模型，也不是 3–5 个版本。
- **suite 已内嵌 fixture 文件**：`@6` 的 `manifest.requires` 记录并校验每个 fixture；
  runner 会把它们物化到隔离执行根后运行。
- **comparator 的任何变化都 block**：P2 没有“授权修改 comparator”的通道。
- **known deviation 尚未接进分类器**：`engine.known` 能加载和查到期，`engine.classify` 仍通过参数接收结构化 KD。
