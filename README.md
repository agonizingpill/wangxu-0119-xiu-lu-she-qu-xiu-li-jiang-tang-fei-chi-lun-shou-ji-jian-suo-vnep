# 锈录

锈录给社区修理讲堂查找已入藏的齿轮标本和有来源页行的讲义片段。对于同叫 spur 的两件齿轮，系统优先按标本号确认实物，也支持近似拼写搜索。管理员审核后发布有标签样例覆盖的检索版本，课堂现场重新检查手记修订与接触许可。

## 演示和测试

用 Python 3.11.2 直接运行：

    python3 -m app demo
    python3 -m unittest
    python3 -m app seed
    python3 -m app call search --role viewer --body '{"query":"hobbnig watermill","contact":true}'
    python3 -m app call edition-report --role operator --body '{"edition":"ED-FIRST"}'

demo 在临时数据库演示字母换位、实物隔离后的课堂签认拒绝和替代展示。SQLite WAL 保留正常运行的展签、手记、搜索及课堂状态。索引流程见 [检索发布](docs/edition.md)，日常器材操作见 [课堂实物](docs/lesson.md)，听众没听懂投票、离线同步与更正规则见 [听众反馈](docs/feedback.md)。

听众备课时可在检索中带 `audience`：同一版手记在同类听众的两堂已签认课上被记为 confusing 后会排到其他命中之后，每堂课一票且只按手记版本累计。离线课评用 `feedback-sync` 补回原课堂，记录带稳定 `ref` 与单调 `revision`：重试不重复计票，迟到旧记录不能覆盖已更正的课评，下一次 `search` 即用更正后的票数。按标本号精确查找与 `edition-grade` 发版测评保持不变。

## Docker

    docker compose up -d --build --wait
    docker compose exec -T api python3 -m app seed
    curl -fsS http://127.0.0.1:18718/health
    docker compose exec -T api python3 -m unittest

用 POST /session 登录，调用 POST /commands/search 获取当前手记。viewer 读取开放检索，operator 修订手记和编课堂资料，admin 可核验接触资格、标注评价查询和发布索引。详细部署与持久化见 [运行手册](docs/operating.md)。
