# Deployment comparisons
将 .github/prompts 下的三个文件复制到项目同名目录，保留已有文件。也可将各文件第二个 --- 之后的正文直接粘贴到 Ask。建议 Medium。每次新会话只附相关内容。以下假定将 metrics.py 和 scope.json 放在仓库根目录。无需提交。
1. 在仓库根目录运行 python3 metrics.py > paths.txt 。大型项目先筛选部署路径，再附路径清单运行 /map-services 。核对服务别名和环境分组。
2. 按 scope.json 示例，每个服务增加一个对象。路径相对仓库根目录，可列多个文件或纯部署目录，不能用通配符。共享文件单列一次。运行 python3 metrics.py scope.json > counts.txt 。脚本按 Git 跟踪的工作区文本计数，含注释和空行，包含所选目录内所有文件。检查输出明细，排除文档、测试和生成文件。空列表代表未知。跨仓库或历史版本请在各自 checkout 单独运行，记录 repo、commit 和本地改动。缺失一部分时标为 partial。
3. /deploy-facts example 每次附 3–5 个相关文件或片段，必要时分开提取 CADP、AAP、手工 SOP。复制结果保存为该服务的 facts.md。
4. 附 facts.md、该服务的 counts 摘录及下方资料，分两次运行 /deploy-case example CADP to AAP 和 /deploy-case example Manual to Automated (AAP)。若目标不同，替换 AAP。分别保存结果。检查引用和算术。
5. 汇总时每服务一行，两种基线分列，不相加。共享文件按 repo 和路径去重，同一批次部署的人力只计一次。标明已覆盖和未知服务数。
## Operational inputs per service
- Environment, host count, release type, start/end boundary, observation period
- Manual / CADP / target for each metric, source and sample size
- Elapsed minutes, active person-minutes across all operators, comparable events/year
- Maintenance events/year by type and active person-minutes/change
- Runbook steps, approvals, validation, rollback, target status and evidence

结合你之前提到的 **Sol 5.6 在 Agent + Extra High 模式下经常重复搜索文件、长时间停留在 Analyzing** 的问题，我建议这次把任务设计成一套可重复执行的分析流程。

你最终需要的是一份给 Marcin 或 management 展示的 **Business Justification Report**，能够量化每个 microservice 的自动化收益，并且有代码证据支撑。

我已经根据你提供的六张照片，整理了一套可以直接放进 VS Code 使用的工具包。

**[deployment-kit.zip](https://chatgpt.com/library?file_id=libfile_ddf6b83af91481919cf22004b919a12d&account_id=personal)**

包含三个 Copilot Prompt Files、一个 Python 统计脚本、配置模板和中文使用说明。

---

# 一、整体设计思路

建议把整个任务拆成四个阶段，让 Copilot 每次只完成一个明确的任务。

```mermaid
flowchart TD
    A[GitHub Repository] --> B[识别所有 Microservices]
    B --> C[Python 统计代码指标]
    B --> D[Copilot 提取部署逻辑]
    C --> E[每个 Service 的 Facts]
    D --> E
    E --> F[CADP → AAP]
    E --> G[Manual → Automation]
    F --> H[Management Summary]
    G --> H
```

具体分工如下。

| 任务 | 执行工具 | 原因 |
|---|---|---|
| 获取文件列表 | Git / Python | 快速、准确 |
| 统计文件数量 | Python | 避免模型数错 |
| 统计代码行数 | Python | 可重复验证 |
| 理解 Ansible 部署逻辑 | Copilot | 需要语义分析 |
| 分析维护成本 | Copilot | 需要结合业务逻辑 |
| 计算时间收益 | 公式及实际数据 | 避免虚构数字 |
| 生成 Management Report | Copilot | 适合总结和写作 |

这样可以显著减少 Sol 5.6 需要搜索和处理的上下文。

---

# 二、把原 PDF 转化成标准报告模板

你截图中的 PDF 实际上有五个核心部分。

1. Technical Architecture Comparison
2. Deployment Time Savings
3. Maintenance Time Savings
4. Code Reduction
5. One-line Summary for Leadership

我建议保留这个结构，同时为两种迁移场景分别设计指标。

## Scenario A — CADP → AAP Migration

这部分基本沿用截图中的结构。

### 1. Technical Architecture Comparison

| Comparison | CADP | AAP |
|---|---|---|
| Repository structure | | |
| Deployment entry point | | |
| Execution model | | |
| Wrapper layer | | |
| Inventory management | | |
| Environment configuration | | |
| Ansible roles | | |
| Shared collections | | |
| Template management | | |
| Dependency management | | |

### 2. Deployment Time Savings

| Metric | CADP | AAP | Improvement |
|---|---|---|---|
| Execution layers | | | |
| Deployment steps | | | |
| Server bootstrapping | | | |
| Parallel execution | | | |
| Manual intervention | | | |
| Deployment duration | | | |
| Annual engineer-hours | | | |

### 3. Maintenance Time Savings

| Routine change | CADP effort | AAP effort |
|---|---|---|
| Add/remove servers | | |
| Update deployment logic | | |
| Change configuration | | |
| Update Jinja2 templates | | |
| Onboard environments | | |
| Upgrade dependencies | | |
| Troubleshoot deployment failures | | |

### 4. Code Reduction

| Metric | CADP | AAP | Reduction |
|---|---:|---:|---:|
| Repositories involved | | | |
| Deployment files | | | |
| Lines of configuration/code | | | |
| Direct role calls | | | |
| Local templates | | | |
| Static inventory files | | | |
| Wrapper layers | | | |

---

## Scenario B — Manual → Automation

这一部分我建议重点突出 **Operational Efficiency、Risk Reduction 和 Repeatability**。

因为原来纯手动部署可能根本没有 deployment code，自动化之后反而增加了代码量，用 Code Reduction 作为主要 KPI 会不合理。

### 1. Deployment Process Comparison

| Deployment activity | Manual | Automated |
|---|---|---|
| Identify target servers | | |
| Retrieve artifacts | | |
| Transfer artifacts | | |
| Backup existing application | | |
| Stop application | | |
| Update configuration | | |
| Install application | | |
| Start application | | |
| Health check | | |
| Rollback | | |
| Deployment logging | | |

### 2. Operational Efficiency

| Metric | Manual | Automated | Improvement |
|---|---|---|---|
| Manual execution steps | | | |
| Server login sessions | | | |
| Engineer hands-on time | | | |
| End-to-end duration | | | |
| Engineers required | | | |
| Annual engineering effort | | | |

### 3. Operational Risk Reduction

| Risk area | Manual | Automated |
|---|---|---|
| Human error | | |
| Configuration drift | | |
| Deployment consistency | | |
| Audit trail | | |
| Rollback capability | | |
| Knowledge dependency | | |
| Environment parity | | |
| Disaster recovery readiness | | |

这个部分尤其适合你之前 Active Trader 在 PAT 环境存在手动部署、环境配置不一致、缺乏可靠 rollback 的情况。

当然，只有实际实现了相应功能，才能在报告里声明这些收益。

---

# 三、VS Code 中具体怎么设置

## Step 1 — 安装我准备好的 Prompt Files

解压工具包，将里面的文件放入你的项目。

```text
your-repository/
├── .github/
│   └── prompts/
│       ├── map-services.prompt.md
│       ├── deploy-facts.prompt.md
│       └── deploy-case.prompt.md
├── metrics.py
├── scope.json
└── README.md
```

保留你原有的 README 和其他配置文件即可，工具包的 README 可以单独存放。

VS Code 官方支持将 `.prompt.md` 放入 `.github/prompts/`，然后通过 Chat 中的 `/` 命令调用，也支持创建用户级 Prompt Files。[code.visualstudio.com](https://code.visualstudio.com/docs/agent-customization/prompt-files?utm_source=chatgpt.com)

如果你不希望这些分析工具进入公司的 Git commit，可以只在本地使用。

**我也不建议把这次任务的规则全部写入你之前设置的全局 `copilot-instructions.md`。** 这些规则只需要在生成报告时使用。

---

## Step 2 — 使用 Python 获取 Repo 文件清单

在 VS Code Terminal 的 repo 根目录运行：

```bash
python3 metrics.py > paths.txt
```

这个脚本不需要安装第三方 Python package。

然后把 `paths.txt` 添加到 Copilot Chat 的上下文，执行：

```text
/map-services
```

### 建议使用

- Mode：Ask
- Reasoning：Medium
- Context：paths.txt
- New Chat：Yes

预期生成类似下面的结果，以下仅为示例。

| Microservice | CADP | AAP | Manual | Status |
|---|---|---|---|---|
| WBRNS | Found | Found | Unknown | Ready |
| Service-B | Found | Found | Unknown | Ready |
| Service-C | Unknown | Found | Runbook | Review |
| Service-D | Found | Unknown | Unknown | Incomplete |

第一步只负责识别 microservice 和对应路径。

**不要在这个阶段让 Copilot 分析 deployment logic 或生成 Business Justification。**

---

## Step 3 — 使用 Python 统计每个 Service 的代码量

根据上一步的结果修改工具包里的 `scope.json`。

例如：

```json
{
  "WBRNS": {
    "CADP": [
      "cadp/wbrns",
      "ansible/roles/wbrns"
    ],
    "AAP": [
      "aap/wbrns"
    ]
  },
  "Service-B": {
    "CADP": [
      "cadp/service-b"
    ],
    "AAP": [
      "aap/service-b"
    ]
  }
}
```

这里的路径需要替换成你实际 repo 的路径。

运行：

```bash
python3 metrics.py scope.json > counts.txt
```

脚本会统计：

- Git tracked files
- Lines of configuration/code
- Local `.j2` templates
- 每个文件的行数
- 每个 service 的合计

我已经在示例 Git 仓库测试过脚本。它统计指定目录中的物理行数，包括注释和空行，因此需要确保选择的是 deployment 相关目录。

如果 CADP 和 AAP 在不同 repo 或不同 branch，需要分别在对应的 checkout 里统计。

---

# 四、让 Copilot 分析单个 Microservice

这是整个流程中最重要的一步。

打开一个新的 Chat，只添加一个 service 的相关文件，例如：

- `deployment.yml`
- `environments.yml`
- `d2o_mapping.yml`
- `Deploy_Application.yml`
- `requirements.yml`

执行：

```text
/deploy-facts WBRNS
```

如果你公司的 VS Code 不方便使用 Prompt Files，也可以直接复制下面这个英文 Prompt。

## Prompt 1 — Technical Evidence Extraction

```markdown
You are a Senior DevOps Engineer performing a
deployment architecture assessment.

TASK
Analyze only the specified microservice.

Microservice: WBRNS

SCOPE
- Use only the attached files.
- Do not search the entire workspace.
- Do not inspect unrelated microservices.
- Do not execute commands.
- Do not modify source code.
- Do not retry missing information.
- Return partial results if evidence is incomplete.

OBJECTIVE
Extract deployment facts for:

1. Existing CADP implementation
2. Target AAP implementation
3. Existing manual deployment process, if documented

ANALYZE
- Deployment entry point
- Execution model
- Wrapper layers
- Inventory management
- Environment configuration
- Ansible role dependencies
- Shared collections
- Jinja2 templates
- Artifact management
- Manual intervention
- Validation and health checks
- Rollback capability
- Auditability

OUTPUT FORMAT

| Metric | CADP | AAP | Manual | Evidence |
|--------|------|-----|--------|----------|

RULES
- Every technical finding must reference a file
  and relevant YAML key or line number.
- Mark missing evidence as Unknown.
- Do not assume features exist simply because
  the platform supports them.
- Do not estimate deployment duration.
- Do not calculate business benefits yet.
- Do not generate a management report.
- Maximum 15 table rows.
- Maximum 3 missing evidence items.

STOP after producing the evidence table.
```

把输出保存为：

```text
analysis/WBRNS/facts.md
```

之后生成报告时，只需要提供 `facts.md` 和统计结果，避免再次读取整个 repo。

---

# 五、生成和截图一样的 Business Justification

新开一个 Chat，添加：

- `facts.md`
- `counts.txt` 中对应服务的部分
- 已知的 deployment time 或 operational data

然后执行：

```text
/deploy-case WBRNS CADP to AAP
```

或者：

```text
/deploy-case WBRNS Manual to Automated (AAP)
```

我已经将下面这种报告生成逻辑整合到工具包的 Prompt File 中。

## Prompt 2 — Management Report Generation

```markdown
Act as a Senior DevOps Engineer preparing a
business justification for technology leadership.

SERVICE
WBRNS

COMPARISON
CADP to AAP Migration

INPUT
Use only the attached technical assessment,
code metrics and operational data.

Do not perform additional repository exploration.

Generate a professional Markdown report using
the following structure:

# Business Justification — CADP to AAP Migration
## [Microservice Name]

Prepared for technology leadership.

Clearly distinguish measured figures,
estimated benefits and assumptions.

## Technical Architecture Comparison

Summarize the current and target implementations.
Explain the major architectural differences.

## 1. Deployment Time Savings

Provide a comparison table covering:
- Execution model
- Deployment layers
- Manual intervention
- Deployment duration
- Engineer hands-on time
- Annual deployment frequency
- Annual engineering hours saved

## 2. Maintenance Time Savings

Compare routine maintenance activities:
- Adding or removing servers
- Updating deployment logic
- Configuration changes
- Template maintenance
- Environment onboarding
- Dependency upgrades

Explain the operational impact of each change.

## 3. Code Reduction

Provide a table:

| Metric | CADP | AAP | Reduction |

Include:
- Repositories involved
- Deployment files
- Lines of configuration/code
- Direct role calls
- Local templates
- Wrapper layers

## 4. Operational Risk Reduction

Explain supported improvements in consistency,
traceability, repeatability and recovery.

## One-line Summary for Leadership

Summarize the strongest measurable business
benefits in one concise sentence.

## Evidence and Assumptions

List supporting evidence and missing information.

STRICT RULES
- Never invent numerical values.
- Never reuse metrics from another service.
- Use Unknown when evidence is unavailable.
- Use N/A for non-applicable comparisons.
- Distinguish measured results from estimates.
- Do not extrapolate across other services.
- Keep the report under 500 words.
- Output Markdown only.

Complete the report and stop.
```

---

# 六、如何计算和截图一样的百分比

截图里面有几个数字可以参考计算方式，但不建议直接应用到其他 microservices。

## 1. Code Reduction

以截图中的 WBRNS 为例：

| Metric | CADP | AAP | Reduction |
|---|---:|---:|---:|
| Repositories | 2 | 1 | 50% |
| Files | 25 | 16 | 36% |
| Lines of code | 789 | 239 | 69.7% |
| Direct roles | 11 | 1 | 90.9% |
| Local templates | 3 | 0 | 100% |

计算公式：

\[
Reduction=\frac{Before-After}{Before}\times100\%
\]

需要注意，部分代码可能只是移到了 shared collection。因此管理层报告里更准确的说法是：

> 70% reduction in service-specific deployment configuration.

这样比笼统地说减少了 70% 的代码更严谨。

## 2. Deployment Time Savings

假设某个 service 有以下数据：

| Metric | Before | After |
|---|---:|---:|
| Deployment duration | 30 min | 10 min |
| Engineer hands-on time | 25 min | 3 min |
| Deployments per year | 90 | 90 |

那么：

- Deployment duration reduction：66.7%
- Hands-on effort reduction：88%
- Annual engineer-hours saved：33 hours

\[
\frac{(25-3)\times90}{60}=33
\]

这里我建议你比原 PDF 做得更严谨一点，明确区分两个指标。

| 指标 | 含义 |
|---|---|
| Wall-clock time | Pipeline 从开始到结束的时间 |
| Engineer hands-on time | 工程师实际参与操作的时间 |

Pipeline 节省了 20 分钟，不一定意味着工程师节省了 20 分钟。

## 3. Maintenance Time Savings

建议让 Copilot 根据下面的输入进行计算。

| Activity | Annual frequency | Before | After |
|---|---:|---:|---:|
| Server changes | 6 | 60 min | 15 min |
| Config changes | 12 | 45 min | 15 min |
| Deployment logic changes | 6 | 120 min | 30 min |
| Environment onboarding | 2 | 240 min | 60 min |

以上为假设数据。

计算结果是每年节省 **25.5 engineer-hours**。

这样 management 如果追问为什么能节省 40%–50%，你就有具体的计算依据。

---

# 七、针对 Sol 5.6 经常卡住的优化

结合你之前的使用情况，我会这样配置这次任务。

| 任务 | Mode | Reasoning |
|---|---|---|
| 识别 microservices | Ask | Medium |
| 分析单个 deployment.yml | Ask | Medium |
| 比较 CADP 和 AAP | Ask | Medium |
| 分析复杂的角色调用关系 | Agent | Medium |
| 生成 Markdown Report | Ask | Medium |
| 创建多个报告文件 | Agent | Medium |
| Management Summary | Ask | Medium |

暂时避免使用 Agent + Extra High。

### 在每次分析 Prompt 中加入以下限制

```markdown
EXECUTION CONSTRAINTS

- Analyze one microservice only.
- Use explicitly provided files.
- Do not recursively explore the repository.
- Do not repeat completed searches.
- Do not read the same file multiple times.
- Do not investigate unrelated dependencies.
- Do not attempt to resolve every unknown.
- If evidence is missing, mark it as Unknown.
- Produce partial results immediately when blocked.
- Stop once the requested output is generated.
```

这些是提示词层面的约束，不能保证模型绝对不会卡住，但可以缩小任务范围。

### 如果再次出现长时间 Analyzing

停止当前请求，在新 Chat 中提供已收集到的资料和下面这段 Prompt。

```markdown
Use only the evidence provided in this message.

Do not perform any additional investigation.
Do not use tools.
Do not search the workspace.

Produce the requested comparison table now.

Mark incomplete information as Unknown.
Return the available results immediately.
```

---

# 八、最终给 Marcin 的汇总报告

如果你的 repo 有十几个甚至几十个 microservices，我建议最终保留每个 service 的详细分析，再生成一份 Portfolio-level Executive Summary。

例如：

| Microservice | Migration | LOC reduction | Time reduction | Annual hours saved |
|---|---|---:|---:|---:|
| WBRNS | CADP → AAP | 69.7% | TBD | TBD |
| Service B | CADP → AAP | TBD | TBD | TBD |
| Service C | Manual → AAP | N/A | TBD | TBD |
| Service D | Manual → AAP | N/A | TBD | TBD |
| **Total** | | | | |

汇总时需要避免重复计算 shared collection、共享 repo 和同一次批量部署的人工时间。两种迁移如果是同一个服务的不同基线，也不能直接把收益相加。

最终文件结构可以是：

```text
analysis/
├── executive-summary.md
├── service-inventory.md
├── WBRNS/
│   ├── facts.md
│   ├── cadp-to-aap.md
│   └── manual-to-automation.md
├── Service-B/
│   ├── facts.md
│   └── cadp-to-aap.md
└── Service-C/
    ├── facts.md
    └── manual-to-automation.md
```

**我的建议是先拿截图中的 WBRNS 做一次完整的试运行。** 因为你已经有一份现成的参考结果，可以验证 Copilot 是否能够识别出 25 vs 16 files、789 vs 239 lines、11 vs 1 roles 等指标。

等这个 service 的分析结果验证通过，再将同一套流程推广到其他 microservices。

目前工具包已经准备好，但我没有访问你的公司 GitHub repo，所以实际目录映射、代码指标和部署收益仍需要在你公司的 VS Code 环境中验证。
