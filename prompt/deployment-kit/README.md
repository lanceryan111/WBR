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
