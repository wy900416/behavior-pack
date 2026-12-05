# notes-a.md — implementer A: where pack specd/cli@2 was unclear

状态：`impl.py` 在训练集上 20/20 通过（`python3 -m engine.frozen run training-suite --source impl.py --root .`）。
下面按「已从语料反推确定」和「pack 没有说清、只能按最字面读法实现」两类记录。

---

## A. 已确定（不是猜测，被语料钉死）

1. **规范记录哈希**：`sha256("\n".join(sorted(规范记录行)))`，**结尾不带换行**，且排除 `hash` 记录。
   用 url-shortener 这一条可同时验证三个值：记录哈希 `39dd1229…`、digest 聚合 `f660d928…`（聚合是对带 `<spec-id>\t` 前缀的清单行做同样拼接）。
2. **规范形式里的 `;` 转义**：标量字段内的 `;` 写成 `\;`（见 `asm` 的 basis：源码是 `POC simplification; the cheapest store`，规范输出是 `\;`）；
   而列表字段（`ctx.non_goals`、`dec.alternatives`、`conf.options`）用 `;` 连接各元素、元素本身不再转义。二者混用是唯一能同时匹配哈希与 digest 清单的解释。
3. **`check` 的 spec 计数**：有 `spec` 记录且 id 不重复就计入，即使该文件同时产出 block（TR-0003 = 1 spec + 1 block；TR-0004 = 1 spec + 1 block；TR-0005 无 `spec` 记录 = 0 spec）。
4. **单文件 vs 目录两种摘要**：目录形态固定打印 `, N plan(s), M change(s)`，文件形态只打印 `checked N spec(s): …`。
5. **`--req` 的记录顺序**：`spec, ctx, req, goal`（TR-0010），与无 `--req` 时的 `spec, ctx, goal, req, …` 不同；说明顺序不是「按类型固定排序」，而是围绕被选中的 req 组织。
6. **`render` 的 view 里 `\;` 会被解回 `;`**，`non-goals` 用 `, ` 连接（与 digest 的 `;`、ctx-card 的 `; ` 三种连接符各不相同）。

## B. pack 没写清、按最字面读法实现的地方

### B1 影响示范用例未覆盖的分支（风险最高）

`pack` 里有三条行为只有 `then` 的文字、没有对应 trace：BEH-005 的 `--format card` 段落、BEH-007 的四个 `error:`/`stale:`/`block:` 分支里除 stale/bad-body 之外的部分、BEH-010 的整段差异输出。这些只能照字面拼：

- **card 首行**：写作 `specd-view sha:<12> …`（**没有** `# ` 前缀，而 slf 首行有 `# `）。照抄。
- **`goal … | <maps comma-separated>`**：pack 说「comma-separated」，但 SLF 的其它列表字段都用 `;`。实现为：SLF 里 `maps` 按 `;` 列表解析/输出，card 里用 `, ` 连接。单值时三种读法一致，多值时可能不同。
- **`digest --baseline` 的差异行**：
  - pack 只给了 `p,s,g,w,th,q,alt,rev,non_goals` 八个标签，但 `corpus/baselines/url-shortener-changed.digest` 唯一的变化是 req 的 **title**（`Resolve a short code` → `Resolve a short link`），**没有对应标签**。实现为回落到字段名：`~ req REQ-URL-SHORTENER-002  title: "Resolve a short link" -> "Resolve a short code"`（方向是 baseline→当前）。
  - 差异里打印的是**解转义后**的人类可读值，不是 `\;` 规范形式（pack 未说明）。
  - 「变了」的时候是否还要打一行汇总（如带计数/路径的头行），pack 只写了「1 when changed」和逐行格式，**未提汇总行**；实现为只打差异行。
  - `+ <type> <id>  <summary>` 里的 `<summary>` 没定义取哪个字段；实现为：spec→summary、goal→signal、req→title、asm→text、dec→question、conf→conflict、ctx/src→text。`ctx`/`src`/`val`/`schema` 没有 id，`<id>` 位置会留空。
  - 记录配对的键取 `(spec-id, type, id)`；同一 spec 内出现两条同类型无 id 记录（两条 `ctx`）会互相覆盖，pack 未定义。
- **`--risks` 的括号**：fixture 的 `conf` 是 `agent (POC)`，输出却是 `(agent, reopen: before production)`。实现为取 `conf` 的第一个空格前 token；不确定真实规则是「截首词」还是「agent/其他 的映射」。
- **`--risks` 的风险列宽**：`high  asm …`（high 后两个空格）。样本里只有 `high`，`medium`/`low` 的对齐宽度无从判断；实现为 `risk + 两个空格`，可能在对齐上与真实实现不同。
- **`--risks` 无命中行**：pack 只说「or a no-match line」，未给文本；实现为 `no risky assumptions`。
- **`render --check` 的 `<os-error>`**：未说明是 `str(exc)` 还是 `exc.strerror`；实现为 `str(exc)`（形如 `[Errno 2] No such file or directory: '…'`）。
- **`render --check` 的判断次序**：先 marker 语法 → 源文件存在 → stale（头部哈希）→ body 比对。pack 用四条并列描述，没规定先后；bad-body 用例的头部哈希是新的，所以该次序不影响已给用例。

### B2 `check` 的校验范围没写全

- BEH-001 的 given 说「specs, plans, and changes 都通过校验」，但**没有任何 plan/change 违规的用例、消息格式或计数规则**。实现只统计 `plans/**/*.md`、`changes/**/*.md` 的数量，不做校验，`warning(s)` 恒为 0。若真实实现会因 plan 的 `spec_sha` 过期而给 warning，这里的摘要数字会不同。
- **`warning` 通道**：摘要里始终有 `N warning(s)`，但 pack 里没有任何行为会产生 warning，也没有消息格式。
- **未给消息文本的两类 block**：
  - `hash` 记录与规范哈希不符（README 提到「reports … a hash mismatch」，但 pack 无消息）。实现为 `<path>:<line>: hash record sha256:<x> does not match canonical sha256:<y>`。
  - req id 前缀不对（README 的变异示范暗示会检查 `REQ-` 前缀）。实现规则为必须匹配 `REQ-<SPEC-ID-大写>-`（fixture 全部满足：`REQ-BROKEN-`、`REQ-DUP-`、`REQ-URL-SHORTENER-`），消息为 `<path>:<line>: requirement id '<id>' does not start with '<prefix>'`。
- **每条记录的必填字段集**：pack 只暴露了 `th`（req.then）与 `p/s/g/w/th` 这组标签。其它类型（spec/src/ctx/goal/asm/dec/conf/link/val）的必填字段与标签是照 SLF 结构猜的；`spec` 的第 6 个字段、`req` 的第 8 个字段在语料里恒为空，按「可选、原样保留」处理。
- **`--root`**：只出现在命令行语法里，没有用例。实现为仅影响打印用的相对路径（以及 plans/changes 的定位仍以 DIR 参数为准）；若真实语义是「以 `--root` 下的 specs 为检查对象」则不同。

### B3 其它未覆盖分支

- 各命令「本命令不认识的旗标」的用法错误：只有 `--check` 有样本（`--check is only valid with render`，**无 `error:` 前缀**）。其余按同样句式外推：`--req/--format is only valid with ctx`、`--allow-empty is only valid with check`、`--baseline/--risks is only valid with digest`。
- `--baseline` 与 `--risks` 同时给：pack 未定义优先级；实现为 baseline 优先。
- `index` 的 `open_conflicts`：语料里没有 `conf` 记录，字段定义无从验证；实现为「`resolution` 为空的 `conf` 记录数」。`index` 是否跳过校验不过的 spec 也未说明（实现为跳过没有 `spec` 记录的文件）。
- `render` 的 Markdown：没有 `asm`/`dec`/`conf`/`link` 或没有 non-goals 时**整节省略**是猜的；`## Conflicts` / `## Links` 两节的标题文本 pack 完全没提（语料里也没有这两类记录），一旦出现就是纯猜。
- `hash`/`ctx`/`render` 遇到不存在的输入文件：boundary 明确把它列进 exclude（「uncaught Python tracebacks … recorded as a known deviation」），所以未定义，实现里 `hash`/`ctx` 会直接抛异常。
- SLF 里 `\` 与 `|` 的转义：语料里没有出现，实现里做了 `\\`、`\|` 的对称转义/解转义。若真实实现不转义 `|`，含 `|` 的文本会不同（不影响现有哈希）。

---

## C. 一句话总结

20 个训练用例唯一没能从 `then` 直接读出来的东西是**规范形式的确切拼装**（转义规则、排序、有无末尾换行），这一层已由三个已知哈希反推锁定；
剩下的不确定集中在**没有示范用例的三块输出**：`ctx --format card` 的分隔符细则、`render --check` 的错误文本、`digest --baseline` 的差异行（尤其「无标签字段」与 `<summary>` 的取值）。
