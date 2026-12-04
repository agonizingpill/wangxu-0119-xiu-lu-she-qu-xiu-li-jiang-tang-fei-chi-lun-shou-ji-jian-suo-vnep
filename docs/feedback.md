# 听众反馈与推荐降序

讲师按目标听众备课时，希望把同一版手记里曾被两堂同类听众的**已签认课堂**记为“没听懂”的片段往后放。每条课堂观察（`teaching_observations` 中 `reaction='confusing'`）对应一堂课、一个资料包条目；投票按手记的具体版本（`notebook_entries.id`）累计，因此旧课评不会算到修订版头上。

## 计票规则

- 只统计 `lesson_kits.state='used'` 的已签认课堂；已取消或仍在组装的资料包不计票。
- 听众按归一化文本匹配（NFKC、大小写折叠、空白折叠），`Repair Seminar` 与 `repair  seminar` 视为同类听众。
- 同一资料包中的同一条手记只有一条当前观察；同步重试或重复登记都不会让一堂课投两票。
- 某版本在同一听众下累计到 **2 个不同课堂**的 confusing 票时，听众维度的 `search` / `recommend` 结果把该版本排在所有未降序命中之后；组内仍按相关度、标本号、手记号排序。
- 不传 `audience` 的检索与 `edition-grade` 发版测评保持原有排序和评分，标本号精确命中路径不变。

每次 `search` 返回的命中额外带 `confusing_votes` 与 `demoted`，顶层带 `audience` 与 `demotion_threshold`；`feedback-tally` 可按听众查看逐版本票数与涉及课堂。

## 在线更正

`kit-observe` 对同一 `kit` + `entry` 再次提交即更正当前观察（upsert），`kit-observations` 与下一次推荐立即使用更正后的反应和票数。也可以使用 `feedback-correct` 显式更正，其新 `revision` 必须高于当前水位。

## 离线同步

离线终端把课评批量补到原课堂：

```
POST /commands/feedback-sync
{
  "batch_id": "BATCH-2026-01",
  "records": [
    {"ref": "FB-0001", "kit": "KIT-CLASS", "entry": 1,
     "reaction": "confusing", "note": "学员跟不上齿比说明", "revision": 1}
  ]
}
```

- `ref`（或 `feedback_id`/`record_id`/`id`）是记录的稳定客户端标识；同一引用重复提交返回 `status:"replayed"`，不重复计票。请求还可带 `Idempotency-Key` 获得整批传输级幂等。
- `revision`（或 `version`/`seq`）是该条课评的单调更正版本。若服务端该课堂条目已有更高水位的更正，迟到的旧记录返回 `status:"stale"` 并写入台账但不覆盖当前观察；当前反应保持为更正后的值，下一次推荐即用更正后的票数。
- 同步会校验资料包存在、已签认、条目确属该资料包；失败批次整体回滚。
- 每条记录的结果含 `status`（`applied`/`replayed`/`stale`）以及该版本在该听众下的实时 `confusing_votes`、`demoted`。
- `feedback-list` 查看同步台账；`kit-feedback-sync`、`observation-sync`、`feedback-batch` 等为同一处理的兼容命令名；`kit-feedback` 等通用别名按载荷形状在同步、台账与计票之间路由。

台账表 `lesson_feedback` 由迁移 `050_feedback.sql` 建立，`teaching_observations` 增加 `revision` 水位列；旧库启动时自动增量迁移。
