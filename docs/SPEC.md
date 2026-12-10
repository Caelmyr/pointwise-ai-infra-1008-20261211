# 接口与持久化字段

标识符由字母、数字、下划线和连字符组成。列表返回顺序由对应工作面决定。日期与版本名称由调用方赋值。

- 清单接收 `cohort`, `locales`, `probes`。每个探针含 `key`, `locale`, `query`, `targets`。
- 索引接收 `edition`, `documents`，每个文档含 `key`, `locale`, `title`, `body`。版本名下的数据不可改写。
- 回执输入 `cohort`, `edition`, `receipts`。每个回执含 `probe`, `revision`, `retrieved`。相同修订必须拥有相同顺序的文档。一次导入内的冲突撤回整个导入。
- 报告输入 `cohort`, `edition`，选填 `floor` 和 `depth`。`floor` 缺省 `3/4`，`depth` 缺省 5。现行报告提供 `scheduled`, `observed`, `hits`, `hit_rate`, `status` 和可配对的清单摘要。
- `activate` 在报告参数之外需要 `channel`、`release` 和 `expected`。首次可省略 `expected`，之后应传当前活动发布标识。`timeline` 可回读历史。
- `search` 输入 `channel`, `query`, `scope` 和可选 `limit`。返回 `items`、实际目录及可选 `next`。`resume` 输入 `token`。检索按查询与许可范围返回非零分结果。
