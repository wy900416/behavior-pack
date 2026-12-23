> **Archived (v1 governance)**: This document describes the removed v1
> `bp hostcheck` and acceptance-record governance layer (removed in commit
> `6d6ad93`). Trust enforcement now relies on `bp protect`, `bp obligations plan`,
> `.github/workflows/trusted-verifier.yml`, and host branch protection rules.

# GitHub 宿主保护配置步骤

> 对应 TODO B-075。这里的设置位于 GitHub 仓库/组织宿主，不能由仓库文件单独
> 强制。仓库内的 `.github/CODEOWNERS`、`.github/workflows/checks.yml` 和
> `bp protect` 提供数据与 CI 语义校验；本手册提供宿主配置顺序、精确参数和
> 只读审计方法。

## 0. 目标与边界

完成配置后，受保护分支应满足：

- 只能通过 Pull Request 修改默认分支 `master`；
- 禁止删除分支和 force push；
- 至少 1 人审批，新提交使旧审批失效，要求 CODEOWNERS 审批、最近一次 push 由他人
  审批、所有 review conversation 已解决；
- 分支必须与最新 base 同步，并跑完六个 CI 矩阵检查；
- ruleset 没有普通候选可用的 bypass actor；
- Actions 默认 token 只读，且不能创建/批准 Pull Request；
- `release` 环境要求人工审批、禁止自审批，并限制可部署的分支/标签；
- CODEOWNERS 覆盖边界、contract、corpus、frozen suite、change scope、known
  deviation、exception、acceptance record、gate 代码和 CI workflow。

仓库内的本地 `status: accepted`、`--force`、proposed preview 和候选提交中的
acceptance/exception 文件都不是宿主授权。只有 GitHub 的规则集、必需状态检查、
人工审批和环境审批构成 merge/release 授权。

需要：仓库管理员权限。下文命令默认仓库为 `wy900416/behavior-pack`，分支为
`master`；如果默认分支或仓库名不同，先替换。

## 1. 先做只读盘点

不要直接修改设置。先保存当前状态，确认已有 ruleset、legacy branch protection、
Actions 权限和 environment：

```bash
gh auth status
gh api repos/wy900416/behavior-pack \
  --jq '{default_branch, private, permissions}'
gh api repos/wy900416/behavior-pack/rulesets
gh api repos/wy900416/behavior-pack/branches/master/protection 2>/dev/null || true
gh api repos/wy900416/behavior-pack/actions/permissions/workflow
gh api repos/wy900416/behavior-pack/environments
```

记录结果。若同时存在 legacy branch protection 和 ruleset，迁移完成后应只保留
一种权威机制；`bp hostcheck` 会对此给出 warning。

## 2. 确认必需状态检查名称

`.github/workflows/checks.yml` 的 `gates` job 使用矩阵
`os × python-version`，展开后的六个检查名称为：

```text
ubuntu-latest / Python 3.10
ubuntu-latest / Python 3.13
windows-latest / Python 3.10
windows-latest / Python 3.13
macos-latest / Python 3.10
macos-latest / Python 3.13
```

这些名称必须与 GitHub 实际显示的 check 名称逐字一致。新仓库第一次配置前，先
开一个最小 PR 触发 workflow，避免规则集里出现尚未被 GitHub 识别的 check。
`bp hostcheck` 会从 workflow 自动推导这些名称，避免手工漂移。

## 3. 配置默认分支 Ruleset（推荐）

推荐使用 Repository Rulesets，而不是 legacy branch protection。

### 3.1 UI 路径

1. 打开仓库 **Settings → Rules → Rulesets → New ruleset → New branch
   ruleset**。
2. 名称：`protect-master`。
3. Target branches：include `master`（或 `~DEFAULT_BRANCH`）。
4. Enforcement status：**Active**。
5. Bypass list：留空。不要为普通实现者、应用或团队添加 bypass。
6. 添加以下规则：
   - **Restrict deletions**
   - **Block force pushes**
   - **Require a pull request before merging**
     - Required approvals：`1`
     - Dismiss stale pull request approvals when new commits are pushed：开
     - Require review from Code Owners：开
     - Require approval of the most recent reviewable push：开
     - Require conversation resolution before merging：开
   - **Require status checks to pass**
     - Require branches to be up to date before merging：开
     - 选择上面六个 `os / Python` check

### 3.2 API payload

把以下内容保存为 `/tmp/protect-master.json`；`master` 不是默认分支时同步修改
`include`：

```json
{
  "name": "protect-master",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": {
    "ref_name": {
      "include": ["refs/heads/master"],
      "exclude": []
    }
  },
  "rules": [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {
      "type": "pull_request",
      "parameters": {
        "required_approving_review_count": 1,
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": true,
        "require_last_push_approval": true,
        "required_review_thread_resolution": true
      }
    },
    {
      "type": "required_status_checks",
      "parameters": {
        "strict_required_status_checks_policy": true,
        "required_status_checks": [
          {"context": "ubuntu-latest / Python 3.10"},
          {"context": "ubuntu-latest / Python 3.13"},
          {"context": "windows-latest / Python 3.10"},
          {"context": "windows-latest / Python 3.13"},
          {"context": "macos-latest / Python 3.10"},
          {"context": "macos-latest / Python 3.13"}
        ]
      }
    }
  ]
}
```

创建 ruleset：

```bash
gh api --method POST \
  repos/wy900416/behavior-pack/rulesets \
  --input /tmp/protect-master.json
```

如果 ruleset 已存在，先取得 id，再用 `PUT
repos/wy900416/behavior-pack/rulesets/<id>` 更新，避免创建重复规则集：

```bash
gh api repos/wy900416/behavior-pack/rulesets \
  --jq '.[] | {id, name, target, enforcement}'
```

## 4. 配置 CODEOWNERS 审查

仓库已包含 `.github/CODEOWNERS`。当前个人仓库使用 `@wy900416`；如果以后转为
组织仓库，应替换为真实维护者/团队 handle。

确认以下路径都有 owner：

- `/specs/systems/*.boundary.yaml`（boundary-owner）
- `/specs/*/behaviors.yaml`、`/specs/*/corpus.jsonl`、`/specs/*/runner.yaml`
  （contract/oracle-owner）
- `/tests/frozen/`（oracle-owner）
- `/changes/`（acceptance-owner）
- `/ledger/known-deviations.yaml`、`/ledger/exceptions.yaml`、
  `/ledger/acceptance/`（acceptance-owner）
- `/engine/`、`/sdd/`、`/cli/`（gate-owner）
- `/.github/workflows/`、`/.github/CODEOWNERS`（ci-owner）

仅提交 CODEOWNERS 文件不够；第 3 步的 ruleset 必须启用
**Require review from Code Owners**，并且 GitHub 宿主必须将该 ruleset 设为
必需通过。`bp hostcheck` 会同时检查文件模式和宿主规则。

## 5. 限制 GitHub Actions 权限

仓库 workflow 自身应声明最小权限；`.github/workflows/checks.yml` 已设置为
`permissions: contents: read`。宿主侧还要把默认 token 设为只读，并禁止
workflow 自行批准 Pull Request：

```bash
gh api --method PUT \
  repos/wy900416/behavior-pack/actions/permissions/workflow \
  -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false
```

UI：**Settings → Actions → General → Workflow permissions**：

- 选择 **Read repository contents and packages permissions**；
- 关闭 **Allow GitHub Actions to create and approve pull requests**；
- 限制可运行 Actions 的来源，避免候选 PR 通过新增第三方 action 获取额外权限。

## 6. 配置 `release` 环境

发布审批必须在受保护环境中完成，不能由实现候选或本地 `--force` 代替。

### 6.1 UI 路径

1. **Settings → Environments → New environment**，名称 `release`。
2. **Required reviewers**：加入仓库 owner/发布审批人；开启
   **Prevent self-review**。
3. **Deployment branches and tags**：选择 **Selected branches and tags**，
   只允许 `master` 和发布标签（例如 `v*`）；不要选择 *No restriction*。
4. 环境 secret 仅在此环境中配置；不要把发布凭证放在仓库级 secret。

### 6.2 API 示例

先取审批人的数字 user id：

```bash
gh api users/wy900416 --jq .id
```

创建/更新环境（将 `<USER_ID>` 替换为数字 id）：

```bash
cat >/tmp/release-environment.json <<EOF
{
  "prevent_self_review": true,
  "reviewers": [{"type": "User", "id": <USER_ID>}],
  "deployment_branch_policy": {
    "protected_branches": false,
    "custom_branch_policies": true
  }
}
EOF

gh api --method PUT \
  repos/wy900416/behavior-pack/environments/release \
  --input /tmp/release-environment.json
```

再显式添加可部署分支和标签策略：

```bash
gh api --method POST \
  repos/wy900416/behavior-pack/environments/release/deployment-branch-policies \
  -f name=master -f type=branch

gh api --method POST \
  repos/wy900416/behavior-pack/environments/release/deployment-branch-policies \
  -f 'name=v*' -f type=tag
```

`protected_branches` 与 `custom_branch_policies` 必须互斥；二者同时为 true/false
会返回 422。

## 7. 只读验证

先验证仓库内控制和实际宿主设置。`bp hostcheck` 只读，不会修改 GitHub。

```bash
export GITHUB_TOKEN=...   # 或 GH_TOKEN；需要读取 rulesets/actions/environments 的权限
python3 -m cli hostcheck \
  --repo wy900416/behavior-pack \
  --branch master \
  --environment release \
  --json
```

退出码：`0` 全部通过，`1` 有缺口，`2` 输入或 API 不可用。

离线审阅时，可以把规范化状态保存为 JSON 后传入：

```bash
python3 -m cli hostcheck --state /tmp/host-state.json --json
```

手动复核：

```bash
gh api repos/wy900416/behavior-pack/rulesets
gh api repos/wy900416/behavior-pack/actions/permissions/workflow
gh api repos/wy900416/behavior-pack/environments/release
```

## 8. 推荐上线顺序

1. 合并 `.github/CODEOWNERS`、`checks.yml` 最小权限和 gate 代码；
2. 开一个最小 PR 触发六个矩阵检查，确认 check 名称稳定；
3. 将 Actions 默认权限改为只读并禁止 Actions 批准 PR；
4. 创建 `release` 环境，配置审批人、防自审批和部署分支策略；
5. 创建/更新 `protect-master` ruleset 为 Active、bypass 为空；
6. 运行 `bp hostcheck`，确认 0 errors；
7. 迁移并删除旧的 legacy branch protection，避免双重规则漂移；
8. 在仓库 About/维护文档中记录本次配置日期和审批人。

### 紧急回滚/例外

- 不要为了合并普通实现 PR 添加长期 bypass。紧急情况下由 owner 临时添加最小范围
  的 ruleset bypass，记录原因和撤销时间，完成后立即移除。
- 发布环境审批撤销必须走 GitHub 审计日志；不要用仓库内 `--force` 或编辑
  `ledger/acceptance/**` 代替。
- 如果 ruleset 配置导致锁死，owner 可临时把 enforcement 改为 `evaluate` 或
  `disabled`，但仍应保留 `bp protect`/测试记录，并在修复后恢复 Active。

## 9. 常见问题

- **`bp hostcheck` 报 403/404**：token 缺少 Rulesets/Administration/Actions/
  Environments 读取权限；重新授予最小只读权限。404 也可能表示该分支尚未配置
  保护，而不是工具错误。
- **required status checks 找不到**：check 名称必须与 workflow job 展开后的
  `name` 完全一致，并在目标分支/PR 上实际运行过。
- **CODEOWNERS 不生效**：确认文件路径是 `.github/CODEOWNERS`、handle 存在，且
  ruleset 开启了 **Require review from Code Owners**。
- **ruleset 与 legacy protection 同时存在**：先确认新的 ruleset 包含全部必需
  规则，再删除 legacy protection；`bp hostcheck` 会对双重机制告警。
- **release environment 无法创建 reviewer**：确认仓库为公共仓库或所在 GitHub
  plan 支持 environment protection rules；组织仓库需使用真实 Team id。

## 10. 官方参考

- [REST API endpoints for rules](https://docs.github.com/en/rest/repos/rules)
- [Available rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)
- [REST API endpoints for deployment environments](https://docs.github.com/en/rest/deployments/environments)
- [REST API endpoints for GitHub Actions permissions](https://docs.github.com/en/rest/actions/permissions)
- [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)
