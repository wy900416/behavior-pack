# B-005 — 旧版 vs 新版手工 diff 与四分类

> **路径已迁移（2026-12-06）**：本文是 2026-12-04 的历史实验记录，正文中的旧路径不可直接执行。
> 当前对应位置：
> `pack/systems/specd.boundary.yaml` → `specs/systems/specd.boundary.yaml`；
> `pack/behaviors/specd.pack.yaml` → `specs/002-specd-seam/behaviors.yaml`；
> `corpus/specd.cli.jsonl` → `specs/002-specd-seam/corpus.jsonl`。
> 当前可执行入口见 [WORKFLOW.md](WORKFLOW.md)。

> 2026-12-04。对象：specd CLI @ `e90eb13`；语料 `corpus/specd.cli.jsonl`（23 条，`specd/cli@1`）。
> 这一步是手工的：没有 engine，没有 classify 代码；diff 来自逐条重跑后人工看。


## 1. 场景

| 版本 | 内容 |
|---|---|
| **old** | specd @ `e90eb13`，原样 |
| **new** | old + CHG-1（**声明过的变更**）+ 一个未声明的改动 |
| **new2** | 独立实现 CHG-1 的另一种读法，其余与 new 相同 |

CHG-1（声明）：“`digest --risks` 每条输出加一个显式标签，便于 grep”，范围 `BEH-SPECD-011`。

- new 的实现：`risk=high asm ...`
- new2 的实现：`[high] asm ...`

未声明改动（故意混入，用来检验 regression）：空 root 的 `check` 退出码从 2 改成 1（`BEH-SPECD-003`）。

## 2. 结果

old vs new：23 条里 2 条有 diff。

| # | trace | behavior | 差异 | 分类 | 判据 | 动作 |
|---|---|---|---|---|---|---|
| D-1 | TR-0006 `check` 空 root | `BEH-SPECD-003` | exit `2 → 1`；stdout/stderr 相同 | **regression** | `BEH-SPECD-003` 不在 CHG-1 scope 内 | block；拒绝这次改动 |
| D-2 | TR-0021 `digest --risks` | `BEH-SPECD-011` | stdout 加 `risk=high` 前缀 | **declared change** | behavior 在 scope 内，差异符合变更意图 | accept；按协议升 `specd/cli@2` 并更新 TR-0021 |
| D-3 | 其余 21 条 | — | 无差异 | clean | — | — |

new vs new2：23 条里 1 条有 diff。

| # | trace | behavior | 差异 | 分类 | 判据 | 动作 |
|---|---|---|---|---|---|---|
| D-4 | TR-0021 | `BEH-SPECD-011` | `risk=high` vs `[high]` | **ambiguity** | 两次独立实现都满足 CHG-1 的字面描述；分叉点是“标签格式未定义” | 开 behavior 问题，收敛后写进 pack；不判定谁对 |

已知偏差（不在语料里，但必须列）：

| # | 现象 | 分类 | 记录 |
|---|---|---|---|
| D-5 | `hash` / `ctx` / `render` 指向不存在的文件时抛出未捕获 traceback，exit 1 | **known deviation** | `ledger/known-deviations.yaml` KD-001 |

## 3. 统计

- old vs new：**1 declared change + 1 regression + 0 unexplained diff**（21 条 clean）。
- 未声明变更的行为：只有 TR-0006 一条 diff，且被分类为 regression，不是 unexplained。
- new vs new2：1 条 ambiguity；没有第二条分叉。
- 四类都出现了：declared / regression / ambiguity / known deviation。

## 4. 结论

1. **分类是可判定的**：每条 diff 都绑定 behavior + scope，不靠“看起来像”。
2. **exit code 必须进 comparator**：D-1 的 stdout/stderr 完全没变，只改退出码；只比输出会漏掉 regression。
3. **scope 必须显式**：CHG-1 如果只写“改 risks 输出”，D-2 和 D-4 就都会变成未定义。
4. **歧义来自变更描述，不来自实现**：new/new2 都合理，分叉说明 pack 少了一句“标签长什么样”。
5. 这轮没有动 `pack@2`：接受 CHG-1 需要新版本、新冻结语料；P0 只做分类，留到 P1 的变更协议（B-022）。

## 5. 证据

- `ledger/2026-12-04-b005-old-new.json`：2 条 diff 的完整记录（argv、exit、stdout diff）。
- `ledger/2026-12-04-b005-new-new2.json`：1 条 ambiguity 记录。
- 复现 harness：`/tmp/bp_diff.py`（一次性，不入库；逻辑 = 逐条跑 + C-01…C-04）。
- 变体补丁（均相对 `e90eb13` 的 `tools/specd.py`）：

```diff
@@ -507,7 +507,7 @@
         print(f"error: {root}: no specs found under {root_path / 'specs'}; "
               "nothing to check", file=sys.stderr)
-        return 2
+        return 1
@@ -963,3 +963,3 @@
-        print(f"{category:<6}asm {rec.get('id', '')}  {text}  "
+        print(f"risk={category} asm {rec.get('id', '')}  {text}  "   # new
+        print(f"[{category}] asm {rec.get('id', '')}  {text}  "      # new2
```
