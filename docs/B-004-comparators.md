# B-004 — Comparator 表（specd CLI）

> **路径已迁移（2026-12-06）**：本文是 2026-12-04 的历史实验记录，正文中的旧路径不可直接执行。
> 当前对应位置：
> `pack/systems/specd.boundary.yaml` → `specs/systems/specd.boundary.yaml`；
> `pack/behaviors/specd.pack.yaml` → `specs/002-specd-seam/behaviors.yaml`；
> `corpus/specd.cli.jsonl` → `specs/002-specd-seam/corpus.jsonl`。
> 当前可执行入口见 [WORKFLOW.md](WORKFLOW.md)。

> 2026-12-04。手写，对应 `pack/systems/specd.boundary.yaml` 的 `comparators`。
> 规则：默认 exact；每条归一化必须有 rule + reason + owner（`GOAL.md` 不变量 5）。
> 2026-12-04 修订：v1 把“stdout 里一个字段”写成 `mask-json-field`，不再用路径指向字符串内部。


## 1. 观察量

一次 trace 的观察量就是 CLI 的三个出口：

| # | 观察量 | 模式 | 规则 | 理由 | owner |
|---|---|---|---|---|---|
| C-01 | `exit_code` | exact | 必须相等 | CI 和调用方只看退出码；0 / 1 / 2 是消费者契约 | yukun-wang |
| C-02 | `stdout` | normalized（仅一个字段） | `mask-json-field(generated_at)`：只替换第一条 JSON 行里 `generated_at` 的**值** | 唯一归一化：specd 用 `datetime.now(timezone.utc)`，时钟不在 input tuple 内且不可注入（`tools/specd.py:718`） | yukun-wang |
| C-03 | `stderr` | exact | 逐字符相等 | 诊断行（`block:` / `warning:` / `error:`）是用户可见行为 | yukun-wang |
| C-04 | stdout/stderr 中的路径 | exact，不归一化 | 固定 `cwd` = 仓库根，`source=` 用 repo 相对路径 | 路径字符串本身就是行为；用环境固定而不是放宽比较 | yukun-wang |
| C-05 | 记录 / JSON 行 / 摘要的顺序 | exact，不归一化 | 实现必须自己排序 | 排序是观察量；重排是 regression，不是噪声 | yukun-wang |

## 2. 归一化规则的精确定义

只对 **stdout 的第一条 JSON 行** 应用，且只替换 `generated_at` 的值：

```text
pattern:  ("generated_at"\s*:\s*)"(?:[^"\\]|\\.)*"
replace:  \1"<ts>"
scope:    stdout line 1 only
```

`expected` 和 `actual` 都要 mask 后再比较。规则的其余语义：

- key 名、冒号、逗号、行序、行数、其余字节都不动 → key 改名会失败。
- 只改第一条物理行 → 第二条行里的同名字段仍然 exact。
- 作用域是 `stdout`，对所有命令生效；目前只有 `index` 输出 `generated_at`，其他命令是 no-op。
  如果未来别的命令也输出同名字段，必须拆 comparator，而不是继续共用这条。
- 这不是“忽略 generated_at 字段”，而是“只把它的值换成占位符”。

**为什么不是 `mask-timestamp` 全局**：那会把任何命令输出里的 ISO 时间都掩掉，放宽面过大。
**为什么不是注入时钟**：specd 没有时钟注入入口；P0 不改被验证系统。这笔记为债，B-012 再决定
是给 specd 加 `SPEC_CLOCK`，还是把 `index` 移出受保护面。

## 3. 明确不比较的观察量

这些已在 boundary 的 `exclude` 里签字，不进入 comparator：

- argparse 的 `--help` / usage 文本（Python 版本相关）。
- 未捕获异常的 traceback（路径与行号环境相关；作为 known deviation 记录）。
- 延迟 / 吞吐（无性能契约）。
- 磁盘上的 `specs/index.jsonl`（CLI 根本不写这个文件）。

## 4. 判定顺序（B-011 实现时照此执行）

```text
1. exit_code 不相等            -> regression
2. mask 后的 stdout 不相等     -> regression
3. stderr 不相等               -> regression
4. 三者都相等                  -> clean
```

任何一条不相等都先报 diff，不猜原因；分类（regression / declared change /
ambiguity / known deviation）是 diff 之后的人工步骤，不是比较器的一部分。

## 5. 覆盖检查

| 命令 | exact 比较的字节 | 归一化字段 | 未覆盖（签字排除） |
|---|---|---|---|
| `check` | stdout + stderr + exit_code | 无（`generated_at` 规则是 no-op） | traceback（文件缺失时） |
| `hash` | stdout + exit_code | 无 | traceback（文件缺失时） |
| `ctx` | stdout + stderr + exit_code | 无 | traceback（文件缺失时） |
| `render` | stdout + exit_code | 无 | `--help` |
| `render --check` | stdout + stderr + exit_code | 无 | 不可读视图的 IO 故障 |
| `index` | stdout 除 `generated_at` 的值 | `generated_at`（C-02） | — |
| `digest` | stdout + stderr + exit_code | 无 | — |
