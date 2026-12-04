# behavior-pack — 行为再生层

这是行为再生层项目的**起点目录**，位于 specd 工作区内，但**不属于 specd seed**。可以整体复制到新工作区。

## 状态（2026-12-04）

- **P0 已通过**：seam = specd CLI；boundary、12 个 behaviors、23 条语料；23/23 replay clean。
- **P1 最小引擎已通过**：`python3 -m engine.check ...` 一条命令输出机器可读 diff 报告，退出码区分 clean / regression。
- **P2 测试与冻结层已通过**：生成器、冻结套件（`tests/frozen/specd.cli@1`，23/23）、变更审计、KD 到期、歧义率；三场景见 `tests/engine/test_p2_scenarios.py`。
- `engine/regenerate` 有再生 prompt、歧义测量，并已完成一次隔离再生实验：两个实现者在 20 条训练上 20/20、3 条留出上 0/3、歧义率 2/12。报告见 [`docs/B-023-regeneration-experiment.md`](docs/B-023-regeneration-experiment.md)。

## 文件

| 文件 | 内容 |
|---|---|
| `GOAL.md` | 目标、八条不变量、人的位置、验收标志、度量、风险 |
| `MODEL.md` | 可落地的数据模型：边界声明、行为包、语料、比较器、冻结测试、diff 分类 |
| `SPEC-TO-PORT.md` | specd 哪些机制直接搬、哪些改、哪些明确不搬；数据映射与最小骨架 |

## 怎么用

```bash
# 复制到新工作区根目录
cp -r <specd>/behavior-pack/* /path/to/new-workspace/
```

然后：

1. 读 `GOAL.md`，确认目标没有歧义。
2. 读 `MODEL.md`，把 `pack/` 的目录和 YAML 结构立起来。
3. 读 `SPEC-TO-PORT.md`，按表决定搬什么。
4. P0/P1 已完成；引擎入口见 `docs/P1-engine.md`。下一步是 P2，**不要先写 UI**。

## 新仓建议布局

```text
pack/systems/*.boundary.yaml
pack/behaviors/*.pack.yaml
corpus/*.jsonl + snapshots/ + fixtures/
tests/frozen/<pack>@<version>/
contracts/
ledger/
engine/
cli/            # 或 app/
```

## 三条不要做

- **不要先写 app/UI**：loop 没验证过，产品化的是想象。
- **不要先写再生引擎**：先手工跑通一次"边界 → 语料 → 比较器 → diff"。
- **不要直接改 specd 的核心来用**：它的 validate→demote 会和速度目标打架；把它当参考和移植源。

## 已定 / 待定

已定：行为包为真相、边界由 owner 声明、同 input 同 output、等价关系按观察量声明、测试从行为包生成并冻结、新仓。

待定（`GOAL.md` 风险清单）：遗留系统 owner、语料来源与脱敏、UI 等价口径、异步顺序口径、已知 bug 策略、测试削弱检测、SDK 锁定、shared state 协调。
