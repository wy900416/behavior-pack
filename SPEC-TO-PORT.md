# specd 移植清单

## 结论

**新仓重建承重结构，移植 specd 的机制性资产；不把新系统长在 specd 的规则体系里。**

原因不是 specd 不好，而是两个承重点不同：

| | specd | 新系统 |
|---|---|---|
| 数据模型 | 文档 + 验证记录 | 行为包 + 语料 + 比较器 |
| 执行模型 | 串行单写者 + 人工 gate | 并行再生 + 机器等价 |
| 优化目标 | 可审计 | 吞吐 |

在这两个点上扩展等于重写；而它的检查器、hash、信息隔离、fence 是便宜可搬的。

## 可移植资产

| 资产 | 位置 | 判断 | 新系统中的角色 |
|---|---|---|---|
| canonical hash（`canon` / `digest`） | `tools/specd.py:209-216` | **保留** | `pack@version` 与证据链；可改为 canonical JSON |
| 转义/解析（`esc` … `dump`） | `tools/specd.py:125-200` | 条件保留 | 只有继续用 SLF 行格式才需要；建议换 YAML/JSON |
| 单记录查找 / 扫描 | `tools/specd.py:219`、`378-390` | 保留思路 | 声明面 vs 实际面对账、orphan 检测 |
| 机械校验 | `tools/specd.py:228-375` | **改造** | 校验 pack 结构、引用、必填；删掉 status 生命周期与 `hash.validated` |
| 空 store 拒绝 | `tools/specd.py:494-537` | **保留** | 没有 pack / 没有语料不得 pass（防空通过） |
| 未声明对账 | `tools/specd.py:494-523` | **保留** | 实际路由/页面/topic/store 未分类 → block |
| plan / CHG 检查 | `tools/specd.py:409-491` | **丢弃/降级** | 改成 change scope 校验；`base_sha` 思路可用于高风险变更 |
| 视图与来源行 | `tools/specd.py:589-657` | 可选 | pack 的人类可读视图 + 防篡改 |
| 记录级 diff | `tools/specd.py:811-936` | **保留** | behavior / test diff 的分类基础 |
| index | `tools/specd.py:704-721` | 暂缓 | 到规模再说 |
| 测试 harness | `tools/tests/test_specd.py` | **保留模式** | 子进程 CLI golden tests；不依赖 pytest |
| CI 形状 | `.github/workflows/specd.yml` | 保留 | 单测 + check + example + empty gate |
| verifier 的信息隔离 | `agents/verifier.md` | **保留** | 测试生成不读实现，换 agent/模型 |
| 高风险 fence + 不可逆清单 | `SPEC.md` §7 | **保留** | 风险分级；只对不可逆动作要求人确认 |
| "describe, infer, label" | `SPEC.md` §7 | **保留** | intent 录入：推断优先、只问高风险 |

## 明确不要搬

- **validate → read-only → demote**（`SPEC.md:260-318`）：任何语义编辑都要重验，速度层不可接受。
- **echo-hash approval**（`SPEC.md:224-245`）：只保留给高风险/不可逆，不做例行 gate。
- **one writer / out-of-band**（`SPEC.md:294-310`）：多 CLI + IDE 的现实下不可执行。
- **SLF 作为 canonical 格式**：语料和比较器是结构化数据，JSON/YAML/SQLite 更合适；SLF 可以只当人读视图。
- **POC 无版本 / mature pack / 五角色 / "no approval in POC"**：语境不同，不需要。
- **index 与 Markdown 视图作为主产物**：视图是派生物，不进主回路。

## 数据映射：spec → pack

| specd | 新系统 |
|---|---|
| `spec` 记录 | 系统 boundary 声明 |
| `src` | intent（原话，append-only） |
| `goal` | behavior + example |
| `req` | behavior + comparator / invariant |
| `asm` / `dec` | assumptions / open questions |
| `val` | equivalence 运行证据 |
| `link` | downstream / consumer 契约 |
| `hash` | `boundary@v` / `pack@v` / suite hash |
| `approval` / `notif` | 只在高风险 lane 保留 |

映射不上的部分（状态机、审批层级、通知）说明它们服务的是审计目标，不是再生目标。

## 环境与许可

- Python 3.10+；测试入口是 `python3 tools/tests/test_specd.py`，**不依赖 pytest**。
- 仓库目前**没有 LICENSE**（TODO T-017）：团队复用或对外展示前先补。
- 没有 CHANGELOG / framework version（T-017）；新仓从第一天就带版本。

## 新仓最小骨架

```text
pack/
  systems/*.boundary.yaml
  behaviors/*.pack.yaml
corpus/
  *.jsonl
  snapshots/
  fixtures/
tests/
  frozen/<pack>@<version>/
contracts/
ledger/
engine/
  regenerate/
  compare/
  classify/
cli/            # 或 app/
```

先做 `engine/compare` 和 `engine/classify`，`engine/regenerate` 最后接。

## 决策规则

- **2 周内要 demo**：在 specd 上做最小延伸（加 `corpus` + `comparator` + 等价检查）当一个 spike，接受它的 gate 摩擦。
- **产品化提速层**：新仓（推荐）。
- 无论哪条，先做 `MODEL.md` §8 的 concierge 验证，再写引擎。
