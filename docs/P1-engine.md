# P1 引擎 — 使用与边界

> 2026-12-04。P1（B-010…B-014）的入口。`engine/regenerate` 仍然没有代码。
> 全部测试：`python3 -m unittest discover -s tests -t .`（98 tests）。


> (2026-12-06) Historical: paths and commands in this report predate the merged feature layout. Current locations are `specs/systems/<system>.boundary.yaml` and `specs/<feature>/behaviors.yaml` / `specs/<feature>/corpus.jsonl`.

## 1. 三个命令

```bash
# 1) 声明校验：结构、引用、unknowns、store 分类
python3 -m engine.validate \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml

# 2) 一条命令跑完 pack + corpus：默认 JSON，退出码 0/1/2
python3 -m engine.check \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml \
  corpus/specd.cli.jsonl \
  --source legacy/specd/specd.py

# 3) 声明 vs 实际：命令来自 argparse 扫描，outcome/behavior/store 来自语料
python3 -m engine.reconcile \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml \
  corpus/specd.cli.jsonl \
  --source legacy/specd/specd.py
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

`known deviations` 目前通过调用参数传入（`[{"id": "KD-001", "behaviors": [...]}]`），
`engine/known.py` 已能加载与检查到期，但分类器仍通过参数接收结构化 KD，尚未自动接线。

## 3. 当前验证到哪

| 项 | 证据 |
|---|---|
| boundary + pack 校验 | `engine.validate`，真实 specd 文件 0 error |
| 语料加载 | 23 条，12 behaviors，3 outcomes，`engine.corpus` |
| comparator | 6 种模式；specd 只归一化 `stdout.generated_at` |
| check | 23 clean，exit 0 |
| 分类 | 1 regression / 1 declared / 1 ambiguity / 1 known deviation 的场景测试 |
| 对账 | 6 个声明命令 = 6 个 argparse 命令，0 error / 0 warning |

## 4. 已知限制

- **runner 只支持 Python CLI**：`python3 <source> <argv...>`。HTTP/MCP seam 需要另一个 runner；
  这不是模型问题，是 P1 的实现边界。
- **命令扫描依赖 argparse 形状**：`add_argument("cmd", choices=[...])`。别的 CLI 框架要换扫描器。
- **known deviation 还没有全自动**：分类器接受结构化输入，但不解析 ledger 的 Markdown。
- **`index.generated_at` 仍是归一化债**：见 `docs/B-004-comparators.md` C-02。
- **没有再生**：`engine/regenerate` 为空；等价只证明“和旧实现一致”，不证明“从 pack 重建”。
- **没有真实流量**：语料是 `source: hand`；验收标志里的 prod seam 还没做。
