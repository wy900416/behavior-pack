# impl.py — 歧义记录（pack 未写清、只能按字面读法实现之处）

状态：`python3 -m engine.frozen run training-suite --source impl.py --root .` → **20/20**
（连跑多次稳定；`suite exit=0`）。仅 `impl.py` 与 `notes.md` 被写入，`corpus.jsonl`、`pack.yaml`、
`training-suite/` 未改动（suite 每次加载都会校验 manifest 里四个文件的 sha256，能跑通即证明未被改）。

下文只记 **pack/boundary 没说清** 的地方。凡是能用语料确定的，我都在语料上验证过，不算歧义
（例如 `hash` 与 digest 聚合 sha256 的拼接口径，见第 0 节，属于"用可执行样例定死"的部分）。

---

## 0. 由语料反推、pack 只说"canonical"而未定义的两处

| 项 | pack 措辞 | 语料定死的口径 |
|---|---|---|
| 规范化行（canonical SLF） | "canonical records" | `type\|f1\|f2…`；标量字段转义集合至少含 `;`→`\;`（`asm` 的 basis 被转义）；`ctx` 的 non-goals 字段是 `;` 分隔的**列表**，其 `;` 不转义 |
| `hash FILE` | 对 canonical records 做 sha256，排除 `hash` 记录 | `sha256("\n".join(sorted(排除 hash 后的 canonical 行)))`，**无尾换行** |
| `digest` 的 `sha256:<aggregate>` | "canonical digest/2 manifest" | `sha256("\n".join(sorted("<spec-id>\t<canonical 行>"))`，排除 hash 记录，**无尾换行** |

这三条只用 TR-0008 / TR-0018 的期望值就能唯一钉死（我穷举了 文件序/排序、有/无尾换行、裸行/带
`spec-id\t` 前缀 共 9 种组合，各自只有一种命中），所以不算歧义。

---

## 1. `check` 的校验范围与 warning

- pack 只给了三类违规：缺 `spec` 记录、`spec` id 重复、缺 `req` 的 `th`。**warning 从未出现**，
  语料 20 条全是 `0 warning(s)`，pack 也没说 warning 由什么触发 → 实现为恒 0，不做任何 warning 检测。
- `corpus/fixtures/url-shortener/README.md` 提到"改坏 req id 会同时报 hash 不匹配"，但**没有任何
  trace 覆盖 hash 不匹配**，pack 也未声明这条校验。若照 README 实现，会给校验通过的正常文件带来
  未知风险 → **不实现 hash 校验**（这也是 README 属实现仓文档、非 pack 契约的原因）。
- 同理不校验：`hash`/`val`/`schema` 记录是否必须存在、`val` 的 checklist/评分格式、`goal.maps`
  指向的 req 是否存在、plan 的 `spec_sha` 是否 stale。
- 缺字段只检查 `req` 的 p/s/g/w/th 五个（标签来自 BEH-SPECD-010 的标签表）。`req` 的 title（第 2
  字段）没有标签、也无样例，**不检查**；其他记录类型的必填字段 pack 未声明，不检查。
- 多条违规的**输出顺序**未定义：实现按"文件路径排序 → 行号顺序"收集，全部 `block:` 写 stderr。
- 一个文件有多个块时报几行、是否去重，未定义：一个缺失字段一行。

## 2. `check FILE` 的 spec 计数

只有 `broken.slf`（有 spec 记录）被按 FILE 检查过，输出 `checked 1 spec(s)`。文件里**没有**
`spec` 记录时计 0 还是 1 没有样例 → 实现为计 0（与该文件"不算一个 spec"的语义一致）。

## 3. `--root`

boundary 列了 `--root DIR`，但 **20 条 trace 全用 cwd（`cwd: "."`）**，无一条传 `--root`。
字面读法：相对路径以 `--root` 为基准做 IO，而**消息里打印的仍是命令行原样给出的路径**
（`block:`、`ok:`、`error:`、`<dir>/specs` 文本都用原样的 argv 字符串），`source=` 也一样。
若真实实现是把 `--root` chdir 过去、消息里带 root 前缀，本实现会不一致——无样例可判。

## 4. `source=` 的 "repo-relative"

- pack/boundary 说 `repo_root` 是"每条 trace 的工作目录（kit root）"，同时 `env.git: present`。
  看不出这个相对路径是 **相对 cwd 算的** 还是 **用 `git rev-parse --show-toplevel` 算的**。
  实现：相对路径原样输出，绝对路径用 `os.path.relpath(path, root)`。**完全不读 `.git`**。
- 在 20 条 trace 里两者恒等（cwd 即 root，且传的就是相对路径），所以不能用语料区分。

## 5. `ctx --format card`

- 语料里 **没有任何 card 样例**（TR-0009/0010 都是默认 slf）。全部按 `then` 的字符串字面拼：
  - 标记行按 pack 给的形式 `specd-view sha:<12> … sha256:<full>`，**没有** slf 形式那样的 `# `
    / render 形式那样的 `> ` 前缀（pack 只在这两处写了前缀，card 处没写）。
  - `maps comma-separated`、`non-goals: <a>; <b>`、`alt:<a>; <b>`、`options:<a>; <b>` 的分隔符宽度
    pack 未写：实现分别取 `", "`（逗号+空格）与 `"; "`（分号+空格）。
  - 无 non-goals 时省略 ` | non-goals: …` 段。
- `--req` 时的**输出顺序**：无样例时 pack 只说"only the matching req and the goals that map to it"。
  按 TR-0010 观测：`spec, ctx, req, goal`（与无 `--req` 时的 `spec, ctx, goal, req` 顺序不同），
  已按观测硬编码。

## 6. `render` 的正文档

pack 只说"first line 是 marker"。正文的形状是从 `corpus/views/url-shortener.md` 反推的
（它同时是 `render --check` 的 oracle，所以正文已被语料钉死，**常规 section 不算歧义**）：

- 已定死：`# 标题` / `> 摘要` / `## Source` + `> 文本 (日期)` / `## Context` + `Non-goals: a, b, c`
  / `## Acceptance` 表 / `## Requirements` 每条 `### id: title` + 五个 `- **X:** …` / `## Assumptions` 表
  / `## Agent Decisions` 表；块间空行；marker 后一个空行；结尾一个换行。
- **未覆盖**：`conf` 与 `link` 记录在 render 里的呈现（样例文件中都没有这两种记录）→ 不渲染。
- **未覆盖**：`ctx`/`goal`/`req`/`asm`/`dec` 为空或 `non-goals` 为空时该 section 是否省略、标题是否
  保留 → 实现为"该块整体省略"，`Non-goals:` 行在列表为空时不打印。
- **未覆盖**：`src` 记录缺失时 `## Source` 的处理 → 省略该块。

## 7. `render --check` 的判定次序与细节

- 次序按 pack 的四条消息字面排序：**marker → 源存在 → stale → body**。因此"既 stale 又被改过正文"
  报 stale（1），不报 block。这个次序在样例上自洽（stale 样例正文是好的；bad-body 样例 sha 是对的），
  但 pack 没有显式声明优先级。
- `error: <view>: <os-error>` 里的 `<os-error>` 未给样例。实现只用 `strerror`（如
  `No such file or directory`），**不带** Python 的 `[Errno 2]` 与文件名后缀。
- body 比较是**逐字节**：包含 marker 后那个空行、包含结尾换行。
- marker 解析：从首行取 `sha256:` 令牌与 `key=value` 令牌；`source=` 用原样字符串做相对解析。
  marker 里 `sha256:` 与 `<full>` 缺失任一项即视为"不是 marker"（exit 2）。
- 未覆盖：view 是目录、源文件存在但不可读、marker 中 `source=` 为空。

## 8. `index`

- `open_conflicts` 的语义 pack 未定义（只出现在 JSON 行的键里，样例恒 0，因为样例没有 `conf` 记录）。
  实现为"resolution 为空的 `conf` 记录数"。
- `reqs` 实现为 `req` 记录条数；`hash` 为 canonical 哈希前 12 个 hex（TR-0017 的 `39dd12290543` 与
  TR-0008 的完整哈希同源，可以确认是前缀）。
- `generated_at` 用 `datetime.now(timezone.utc)` 截到秒后 `isoformat()`；该字段被 comparator 的
  `mask-json-field` 屏蔽，取值不受约束。
- `index` 作用在 FILE 上（boundary 只写 DIR）：实现容忍并按单 spec 输出，无样例。

## 9. `digest --baseline` 的差异输出

**只有"相等"这一条分支有样例**（TR-0019）。changed 分支仅按 `then` 的格式串字面实现：

- 标签表：**只**用 pack 声明的 `p,s,g,w,th,q,alt,rev,non_goals`，外加 `t`（见下）。
  未列标签的字段（如 `asm` 的 basis、`dec` 的 chosen/why/revisit、`spec` 的任一字段）发生变化时
  **不输出字段行**（pack 的标签表看起来是穷举的，因此不臆造标签），但仍以 exit 1 结束。
- `t` 是为 `req` 的 title 加的：pack 把 `then` 缩写成 `th` 而不是 `t`，只能解释为 `t` 已被 title 占用；
  而 `corpus/baselines/url-shortener-changed.digest` 的唯一差异恰好就是 `req` 的 title。这条是**推断**，
  pack 从未写出 `t`。
- 未定义：差异行的**排序**（实现：spec id 升序 → 记录按 (type,id) 升序 → 字段下标升序）；
  `+`/`-` 行的 `<summary>` 取哪个字段（实现：spec→summary、req→title、goal→signal、asm→assumption、
  dec→chosen、ctx→text、src→text、val→result、conf→conflict、link→target）；
  `spec` 级变化是否另有 `~ spec <id> …` 汇总行（实现：不输出）；
  `val` 是否只在自身变化时打印（实现：仅在 `val` 行本身变化时打印一次 `~ val (revalidated)  [id]`）；
  baseline 缺 `digest/2` 头行时如何处理（实现：按位置跳过第 1 行，其余按 `<spec-id>\t<record>` 解析）。
- "unchanged" 的 `<n>`：实现为当前 spec 数（样例 1 对 1）。

## 10. `digest --risks`

只有一条样例（一个 high-risk 且 `conf` 为 `agent (POC)` 的 asm）。字面实现：

- 命中条件：`risk == "high"` **或** `conf` 以 `agent` 开头（pack 说 "high-risk or agent-confirmed"）。
- 行格式按样例：`<risk>  asm <id>  <assumption>  (<who>, reopen: <revisit>)  [<spec-id>]`（两空格）。
- `(<who>, …)` 里的 `who` 由样例 `agent (POC)` → `agent` 反推：取 `conf` 到第一个 `(` 之前的部分。
  pack 未解释 `conf` 的 `who (when)` 结构。
- 顺序按 invariant `high-risk-before-agent-confirmed`：先 high 组，再 agent 组。
- **无命中行文案未给**：实现为 `no risky assumptions`。这是纯猜测，无任何样例支撑。
- 未定义：`--risks` 与 `--baseline` 同时给出时的行为（实现：`--risks` 优先，忽略 baseline）。

## 11. 转义与字段类型

- 可观测的转义只有 `;`（`asm` 的 basis）与"列表字段的 `;` 不转义"（`ctx` 的 non-goals）。
  实现把转义集合定为 `\`、`|`、`;`，列表字段（`ctx[2]`、`dec[5]`、`conf[4]`）逐项转义后用 `;` 连接。
  `|` 与 `\` 的转义行为**无样例**。
- 哪些字段是列表字段，pack 未声明；`dec` 的 alternatives、`conf` 的 options 只是从 card 格式
  `alt:<a>; <b>` / `options:<a>; <b>` 推断为列表。`goal` 的 maps 按 pack "comma-separated" 处理为
  **标量文本**（不做 `,` 切分也不转义 `,`），因为语料里只有单值。
- 不带 `|` 的行（畸形记录）未定义：实现把它当成只有一个 token 的记录，原样回写。

## 12. 用法错误

- 只有两条样例：`--check is only valid with render`（**没有** `error: ` 前缀）与
  `error: <path>: not a directory`（给的是不存在的路径）。
- 其余用法错误的文案 pack 未给：`check` 无路径、未知选项、`hash` 参数个数不对、`--req`/`--format`/
  `--baseline`/`--root` 缺值、未知子命令 → 实现统一用 `error: …` 形状并 exit 2，均为**自拟**。
- 注意 `check <不存在路径>` 与"存在但不是目录/文件的特殊路径"都归为 `not a directory`（后者无语料）。
- `hash`/`ctx`/`render` 对不存在的输入文件：boundary 把未捕获 traceback 列为 known deviation、
  明确不作 oracle，因此本实现改为打印 `error: <os-error>` 并 exit 2（与"traceback"不同，但该面被 excluded）。

## 13. 结果与边界

- 20/20 通过；未对训练集之外的 trace 做任何反推（没有尝试构造 held-out 的期望输出）。
- 第 9 节的 `t` 与第 10 节的 `no risky assumptions` 是全文仅有的两处主动猜测，均已在此标注。
