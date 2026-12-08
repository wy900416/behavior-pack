# B-023 — 真实 N 版本再生实验

> **路径已迁移（2026-12-06）**：本文是 2026-12-04 的历史实验记录，正文中的旧路径不可直接执行。
> 当前对应位置：
> `pack/systems/specd.boundary.yaml` → `specs/systems/specd.boundary.yaml`；
> `pack/behaviors/specd.pack.yaml` → `specs/002-specd-seam/behaviors.yaml`；
> `corpus/specd.cli.jsonl` → `specs/002-specd-seam/corpus.jsonl`。
> 当前可执行入口见 [WORKFLOW.md](WORKFLOW.md)。

> 2026-12-04。两个隔离子代理，从同一 pack + 20 条训练语料 + 再生 prompt 独立实现 specd CLI；
> 3 条用例留出，不进入它们的输入。目标不是“写一个能用的 specd”，而是回答：
> **行为包是否足以让独立实现收敛？分叉处是不是包的缺口？**

> **2026-12-04 更新**：报告里的三处缺口已由 pack@2 补上（`changes/CHG-2.yaml`，
> `tests/frozen/specd.cli@2`）。本报告保留 pack@1 的原始结果；下一轮用 v2 重跑才能验证修补效果。

> **2026-12-05 更新**：外部第二个实现者（pack@2，另一个 checkout）报告 22/23，留出 2/3，
> 唯一失败是 `t:` vs `title:`；这组数字是转述、未在本仓库复现。pack@3 已把 `title` 写进
> label 表，并加了一条多 map 的 card 用例（`TR-0024`）钉死 maps 分隔符；`CHG-3` 审计通过。
> 本报告仍保留 pack@1 的原始实验。


## 1. 协议

| 项 | 内容 |
|---|---|
| seam | specd CLI，boundary `specd@1`，pack `specd/cli@1` |
| 训练语料 | 23 条中的 20 条；去掉 `TR-0011`、`TR-0016`、`TR-0020` |
| 留出 | `TR-0011`（ctx --format card）、`TR-0016`（render --check bad marker）、`TR-0020`（digest changed baseline） |
| 每个实现者拿到的 | `prompt.md`、`boundary.json`（已去掉 `source`/`entry` 和旧实现路径）、`pack.json`（examples 已过滤）、`corpus.jsonl`（20 条）、`corpus/fixtures`、`training-suite/`（20 条）、`engine/` 副本 |
| 信息隔离 | 指令隔离，不是沙箱。目录里没有旧实现；输入里没有旧实现路径。一个实现者从“未被任何 trace 使用的 fixture”推断出留出 id，但没有看到留出期望输出。 |
| 自检 | 两个实现者都跑训练套件：**20/20 pass** |
| 评估 | 从仓库根跑完整 23 条冻结套件；再跑 pairwise ambiguity |

两个实现者使用同一个 provider/model（当前只配置了一个），所以这是“同模型、独立上下文”的 N=2，
不是跨模型实验。

## 2. 结果

| 实现 | 训练 20 | 留出 3 | 完整 23 | 留出失败 |
|---|---|---|---|---|
| A（914 行） | 20/20 | **0/3** | 20/23 | TR-0011, TR-0016, TR-0020 |
| B（830 行） | 20/20 | **0/3** | 20/23 | TR-0011, TR-0016, TR-0020 |

歧义率：2 个分叉 case / 2 个 behavior / 12 个已声明 behavior = **0.167**。

分叉只出现在 `TR-0011`（BEH-SPECD-005）和 `TR-0016`（BEH-SPECD-007）。`TR-0020` 两边都错，
而且**错得一样**，所以不计入歧义。

## 3. 三个留出用例

### TR-0011 — `ctx --format card`

期望输出是一行 card provenance，然后 `spec | ...`、`ctx | ...`、`req | ...`、`goal | ...`
的紧凑记录（和默认格式的记录行相同，只是 provenance 不同）。

两个实现都发明了 Markdown card：

- A：`## URL Shortener` + `- **Spec:** ...`、`- **Owner:** ...`、requirement/goal 列表。
- B：`# URL Shortener` + `> summary` + `- stage: poc`、`- requirements: 2` 等计数字段。

→ 分叉，且都不对。包只写了 “card”，没有格式或例子。

### TR-0016 — `render --check` 的坏 marker

期望：

```text
error: corpus/views/bad-marker.md: first line is not a specd-view provenance marker
```

- A：`error: corpus/views/bad-marker.md: not a specd view`
- B：`unusable: corpus/views/bad-marker.md: missing specd-view marker`

→ 分叉。退出码 2 可以从 `then` 推出来，错误文案没有任何依据。

### TR-0020 — `digest --baseline` 检出变化

期望是字段级 diff：

```text
~ req REQ-URL-SHORTENER-002  title: "Resolve a short link" -> "Resolve a short code"
```

两个实现都输出整行 `-` / `+`：

```text
- url-shortener	req|REQ-URL-SHORTENER-002|Resolve a short link|...
+ url-shortener	req|REQ-URL-SHORTENER-002|Resolve a short code|...
```

→ 收敛但错误。包只写了 “1 with per-record diff lines”，两种读法都符合字面；这一条**歧义率为 0
但正确率为 0**。

## 4. 结论

1. **训练集 20/20 说明包 + 语料对“有例子的路径”是足够的**。两个独立实现能从 20 条 trace 里
   推断出记录编码、hash、排序、provenance、退出码；这不是巧合，两个实现还各自复现了 20/20 的
   字节级输出。
2. **留出 0/3 说明失败集中在“没有例子”的格式上**。不是 agent 不会写代码，是包没有说清楚。
3. **歧义率是风险的下界，不是上界**。TR-0020 两边一致但都错——只比较实现之间会漏掉这种
   “共同误读”。必须同时和冻结套件比较。
4. **最贵的不是再生，是补观察量**。两个实现者各自列出了同样的缺口：card 布局、错误文案、
   diff 格式、`--root` 语义、plans/changes 校验、`--risks` 无匹配文案。
5. 这次实验支持 `GOAL.md` 的主张：**分叉不是“谁对谁错”，是一个 behavior 问题**。这里三个
   留出 case 正好对应三个空白的 behavior 细节。

## 5. 建议

1. ~~把三条留出 trace 补进 pack/corpus~~ **已做（2026-12-04）**：pack@2 把 card 格式、bad-marker 文案、
   digest diff 格式写进 `then`；suite v2 已签入，CHG-2 审计通过。
   **2026-12-05**：pack@3 继续钉死 `title` 标签和多 map 分隔符（`TR-0024`）。下一步是拿 pack@3
   重跑本实验，并尽量用不同模型。
2. 对没有例子的格式，在 pack 里显式写 `unknowns` 或一行 canonical 期望，而不是让实现者猜。
3. 至少跑 3–5 个实现、尽量跨模型；N=2 的 0.167 置信区间很宽。
4. 保持“实现 vs 期望”和“实现 vs 实现”两条比较同时存在；只做后者会漏掉共同误读。
5. 真正的沙箱隔离（或只读输入挂载）比指令隔离可靠；本次一个实现者已从 fixture 使用情况
   猜出了留出 id。

## 6. 证据与复现

- 协议、哈希、结果：[ledger/2026-12-04-regen/README.md](ledger/2026-12-04-regen/README.md)
- 两个实现：[impl-a.py](ledger/2026-12-04-regen/impl-a.py)、[impl-b.py](ledger/2026-12-04-regen/impl-b.py)
- 逐条 diff：[eval.json](ledger/2026-12-04-regen/eval.json)
- 复现：

```bash
cd ledger/2026-12-04-regen
python3 evaluate.py
# a: 20/23 pass; b: 20/23 pass
# ambiguity: 2 case(s), 2 behavior(s), rate=0.1667
```

## 7. 限制

- 两个实现者同模型、同 provider；不是跨模型实验。
- 只有 3 条留出，0/3 与 2/12 都只是点估计。
- 隔离靠指令，不是文件系统沙箱；输入已做路径清洗，但不能证明实现者没有读到目录外的内容。
- 两个实现各约 900 行，没有逐行审查；它们只作为“行为是否收敛”的证据，不是生产代码。

## 8. 第二轮：pack@2 重跑（2026-12-05）

`CHG-2` 补齐了三处格式后用同一协议重跑（20 条训练，同样留出 `TR-0011`/`TR-0016`/`TR-0020`）。

| 轮次 | pack | 实现 A | 实现 B | 留出 | 歧义率 |
|---|---|---|---|---|---|
| 1 | `specd/cli@1` | 20/23 | 20/23 | 0/6 | 0.167 |
| 2 | `specd/cli@2` | **23/23** | **22/23** | **5/6** | **0.083** |

唯一分叉是 `TR-0020`（`BEH-SPECD-010` 的 baseline 差异行）：A 回落到字段名 `title:`，B 依据
`then` 写作 `th` 推断 `t` 被 title 占用而输出 `t:`。两者都能从 pack 合法推出——`CHG-2` 的
label 表列了 `p,s,g,w,th,q,alt,rev,non_goals`，没有 `title`，而 `url-shortener-changed.digest`
里唯一的变化恰好就是 req 的 title。

结论：`CHG-2` 修好了它针对性补的两处（card、bad-marker 文案，两个实现都字节级命中），
第三处（`title` 无标签）没修好，且只有靠 N=2 的成对比较才暴露——A 单独 23/23 会把它盖住。

证据：[ledger/2026-12-04-regen/pack2/](ledger/2026-12-04-regen/pack2/README.md)
（`build_kit.py`、`evaluate.py`、`impl-a.py`、`notes-a.md`、`eval.json`、B 的实现见
[ledger/2026-12-05-external-b/](ledger/2026-12-05-external-b/impl-b.py)）。

## 9. pack@3（2026-12-05）

`CHG-3` 把 `title` 写进 `BEH-SPECD-010` 的 label 表，并加了一条多 map 的 card trace `TR-0024`
（现在是 pack@3 的训练数据）。拿两个 pack@2 实现直接跑 v3 只能算 sanity check：

| impl | v2 (23) | v3 (24) | v3 失败 |
|---|---|---|---|
| A | 23/23 | 23/24 | `TR-0024`：maps 用 `, `；空 non-goals 仍打印 `| non-goals: ` |
| B | 22/23 | 22/24 | `TR-0020`（`t:`）；`TR-0024`（maps 保留 `;`，canonical hash 也不同） |

两者都早于 pack@3，所以这不是 pack@3 的结论。它说明：分隔符现在有可执行样例；同时暴露一个
新候选——空 `non-goals` 时是否省略 `| non-goals:` 段，pack 还没写。下一个真正的 round 应该用
pack@3 重新生成实现（21 条训练，3 条留出），而不是拿旧实现直接跑新套件。

## 10. 第三轮：pack@4，21 训练 / 3 留出（2026-12-05）

pack@4 在 pack@3 的 `title` 标签、多 map 用例和空 `non-goals` 规则之上，用 **21 条训练**
（包含 `TR-0024` 多 map 用例）和同样的 3 条留出重跑了隔离实验。

| impl | 训练 21 | 留出 3 | 完整 24 |
|---|---|---|---|
| A（1093 行） | 21/21 | **3/3** | **24/24** |
| B（1078 行） | 21/21 | **3/3** | **24/24** |

歧义率 **0.000**（0 分叉 case / 0 behavior / 12 declared）。

三轮对比：

| 轮次 | pack | 训练 | A | B | 留出 | 歧义率 |
|---|---|---|---|---|---|---|
| 1 | `specd/cli@1` | 20 | 20/23 | 20/23 | 0/6 | 0.167 |
| 2 | `specd/cli@2` | 20 | 23/23 | 22/23 | 5/6 | 0.083 |
| 3 | `specd/cli@4` | 21 | **24/24** | **24/24** | **6/6** | **0.000** |

检查了两个实现：没有 trace id 表、没有读 `training-suite/` 或 `corpus.jsonl`、没有
subprocess/旧实现引用；只读 CLI 本来就要读的文件。

**结论**：对这个 seam，pack@4 + 21 条训练足以让两个独立实现收敛并覆盖 3 条留出；上一轮
0/6 的留出现在是 6/6。这支持“分叉是 pack 缺口，补上观察量后收敛”的论点。

**限制**：N=2、同 provider/model；留出的输入 fixture 在 kit 里可见（`bad-marker.md`、
changed baseline、card fixture），两个实现者都主动探测了它们，虽然期望输出不在 kit 里；
隔离靠指令而非沙箱。下一轮若要更严格：从 kit 移除留出专用 fixture、跨模型、N≥3。

证据：[ledger/2026-12-05-regen3/](ledger/2026-12-05-regen3/README.md)。
