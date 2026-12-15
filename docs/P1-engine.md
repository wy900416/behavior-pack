# P1 引擎 — 使用与边界

> 2026-12-08 更新。P1（B-010…B-014）的当前入口。英文主入口见
> `docs/WORKFLOW.md`；本页保留 P1 引擎的显式输入用法，方便直接调试引擎。
> 全部测试：`python3 -m unittest discover -s tests -t .`。

当前 feature layout 将所有可执行输入放在 feature 目录：

```text
specs/systems/specd.boundary.yaml
specs/002-specd-seam/behaviors.yaml
specs/002-specd-seam/corpus.jsonl
legacy/specd/specd.py
```

## 1. 三个命令

```bash
# 1) 声明校验：结构、引用、unknowns、store 分类
python3 -m engine.validate \
  specs/systems/specd.boundary.yaml \
  specs/002-specd-seam/behaviors.yaml

# 2) 一条命令跑完 pack + corpus：默认 JSON，退出码 0/1/2
python3 -m engine.check \
  specs/systems/specd.boundary.yaml \
  specs/002-specd-seam/behaviors.yaml \
  specs/002-specd-seam/corpus.jsonl \
  --root . \
  --source legacy/specd/specd.py

# 3) 声明 vs 实际：命令来自 argparse 扫描，outcome/behavior/store 来自语料
python3 -m engine.reconcile \
  specs/systems/specd.boundary.yaml \
  specs/002-specd-seam/behaviors.yaml \
  specs/002-specd-seam/corpus.jsonl \
  --root . \
  --source legacy/specd/specd.py
```

正常输出应包含 `checked ...: 0 error(s)`、`summary ... clean` 和
`reconciled 25 trace(s): 0 error(s), 0 warning(s)`，三个命令均 exit 0。

日常验证优先使用统一入口：

```bash
bp check --feature 002-specd-seam
bp reconcile --feature 002-specd-seam
```

`engine.check` 的退出码：

| code | 含义 |
|---|---|
| 0 | 没有 regression（clean / declared change / known deviation / 已记录的 ambiguity） |
| 1 | 至少一条 regression |
| 2 | 声明、语料或实际输出不可用（validation / loader / comparator 错误） |

## 2. check 的输入与输出

- 默认用 `--source` 逐条执行 `python3 <source> <inbound.argv>`，cwd = `--root`（默认 `.`），
  然后与语料 `outbound` 比较。
- `--actuals FILE`：不跑实现，直接读 `{"id": "...", "actual": {"exit_code":..., "stdout":..., "stderr":...}}`。
  用来复现一次录制的 diff，或在没有运行时的情况下测试分类。
- `--change changes/<id>.yaml`：声明变更范围。`status: proposed` 时 scope 内 diff 只标 `hold`，
  `accepted` 才标 `accept`。
- `--format markdown`：人读视图；默认 JSON 是机器可读报告。
- `--out FILE`：写文件而不是 stdout。

报告顶层字段：`boundary`、`pack`、`change`、`change_status`、`exit_code`、`summary`、`results[]`。
每条 result 含 `trace`、`behavior`、`class`、`action`、`differences[]`。

分类优先级（`engine/classify/report.py`）：

```text
ambiguity > clean > declared change > known deviation > regression
```

`bp check` 默认加载 `ledger/known-deviations.yaml`，并拒绝未知 behavior/trace/comparator
路径或已到期的条目；直接调用 `engine.check` 时可用 `--known-deviations` 指定账本。

## 3. 当前验证到哪

| 项 | 证据 |
|---|---|
| boundary + pack 校验 | `engine.validate`，真实 specd 文件 0 error |
| 语料加载 | 25 条，12 behaviors，3 outcomes，`engine.corpus` |
| comparator | 6 种模式；specd 只归一化 `stdout.generated_at` |
| check | 25 clean，exit 0 |
| 分类 | 1 regression / 1 declared / 1 ambiguity / 1 known deviation 的场景测试 |
| 对账 | 25 traces；6 个声明命令 = 6 个 argparse 命令，0 error / 0 warning |

## 4. 已知限制

- **runner 只支持 Python CLI**：`python3 <source> <argv...>`。HTTP/MCP seam 需要另一个 runner；
  这不是模型问题，是 P1 的实现边界。
- **命令扫描覆盖常见静态 argparse 形状**：
  `add_argument("cmd", choices=[...])` 和 `add_subparsers().add_parser(...)`
  （含 `name=` 与 `aliases=`）。动态生成命令或使用别的 CLI 框架时，仍应
  显式提供实际命令集合。
- **增量接入尊重 boundary exclusion**：实现中存在、但
  `faces.upstream.operations` 未声明的命令，如果其名称命中
  `boundary.exclude[].what` 的首个命令标记或 glob，会被报告为 warning，并
  带出 risk owner，而不是 error。未命中 exclusion 的额外命令仍为 error。
- **known deviation 还没有全自动**：分类器接受结构化输入，但不解析 ledger 的 Markdown。
- **`index.generated_at` 仍是归一化债**：见 `docs/B-004-comparators.md` C-02。
- **再生是外部的**：`bp regen` 只生成 pack-only prompt；等价由 `bp diff` 和
  `engine.frozen run` 验证。
- **没有真实流量**：语料是 `source: hand`；验收标志里的 prod seam 还没做。
