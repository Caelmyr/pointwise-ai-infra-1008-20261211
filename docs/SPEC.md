# 接口与持久化字段

标识符由字母、数字、下划线和连字符组成。列表返回顺序由对应工作面决定。日期与版本名称由调用方赋值。

- 清单接收 `cohort`, `locales`, `probes`。每个探针含 `key`, `locale`, `query`, `targets`。清单在首次登记时冻结：同 cohort 的重复登记必须是同一快照，探针身份、归属语言与目标文档此后以清单为准。
- 索引接收 `edition`, `documents`，每个文档含 `key`, `locale`, `title`, `body`。版本名下的数据不可改写。
- 回执输入 `cohort`, `edition`, `receipts`。每个回执含 `probe`, `revision`, `retrieved`。相同修订必须拥有相同顺序的文档。一次导入内的冲突撤回整个导入。
- 报告输入 `cohort`, `edition`，选填 `floor`（缺省 `3/4`）和 `depth`（缺省 5）。
  - 判定以冻结清单为分母：每个清单探针只采用其在该 cohort+edition 下**最高有效修订**的回执头（`current_receipts` 按最大 revision 选定，与导入顺序、批次切分无关）；重发只计重复，旧修订不替换新头，清单外探针与清单外回执不能补足缺失探针。
  - 每个语言片区返回 `locale`, `scheduled`（清单数）, `observed`（有采用头的探针数）, `unobserved`（缺回执探针数）, `hits`（在 `depth` 内命中目标的探针数）, `misses`（已观测但深度内未命中数）。
  - `hit_rate` 与 `status`（`pass`/`fail`/`empty`）仍是**已观测探针口径**的旧诊断，保留给既有调用方；片区是否可承诺以新的 `commit_status` 为准：
    - `committed`：最坏界限 `hits/scheduled >= floor`，即缺回执全部不命中也能保住底线，**只有该状态的片区可被承诺**；
    - `unproven`：`lower_rate < floor <= upper_rate`，现有证据尚未证明达标，但缺回执全部命中时仍可能达标（尚未证明）；
    - `impossible`：`upper_rate < floor`，即使所有缺回执全部命中也达不到底线（已经确定无法达标）；
    - `empty`：清单声明了该语言但没有任何探针（`scheduled=0`，界限比率为 `null`），保留明确的空清单状态。
  - `lower_rate`/`upper_rate` 与 `bounds.missing_all_miss`、`bounds.missing_all_hit` 分别给出缺回执全部不命中、全部命中时的命中数与比率界限。顶层 `acceptance.committable_locales` 汇总可承诺片区。
  - 顶层另有 `aggregate`（仅统计已观测清单探针的 MRR）与 `off_roster`（清单外回执头数量），语义不变。
- `activate` 在报告参数之外需要 `channel`、`release` 和 `expected`。首次可省略 `expected`，之后应传当前活动发布标识；`timeline` 可回读历史。
  - 可选 `policy`，缺省 `safe`：把候选索引**作为一个不可拼接的索引代**发布，声明范围 `scope` 取“报告 `committed` 且候选索引中确有该语言文档”的片区交集（按清单语言顺序）。这是默认行为：已通过证据保证的语言尽早拿到新一代检索结果；未证明或索引缺失的语言不进入本次日目录范围。
  - `policy=full` 为严格全范围门禁：只有清单中全部语言均 `committed` 且均在候选索引中存在时才发布全清单范围，否则返回 `action:"held"` 且不写发布、不动活动指针，`blocked`/`blocked_details` 列出原因（`unproven`/`impossible`/`empty`/`absent_from_index`）与 `safe_scope`。
  - `safe` 下若可承诺范围为空，同样返回 `held`（`reason:"no_safe_candidate_scope"`），继续保留当前可用目录。
  - 部分范围发布成功时响应含 `locale_decisions`、`blocked`（被排除语言）、`excluded` 与 `cost`；当新范围相对当前活动发布发生收缩时，`cost.kind="scope_contraction"` 记录 `previous_release`、`previous_scope`、`published_scope`、`dropped_locales` 与代价说明。发布记录 `releases.scope` 即该日目录的唯一范围声明；一个日目录只有一个 `edition`，不存在索引代拼接，也不提供两份结果供调用方选择。
  - 同一 `(channel, release)` 重复激活且决策快照一致时返回 `action:"existing"`；同一 release 标识描述不同决策会报错。
- `search` 输入 `channel`, `query`, `scope` 和可选 `limit`。返回 `items`、实际 `release`/`edition`/`scope` 及可选 `next`。检索按查询与**已发布范围**验证许可：请求范围是发布范围子集时才在该发布索引代上排名，返回非零分结果；超出已发布范围时返回 `status:"scope_unavailable"`、`release`/`edition`（当前活动目录）、`requested_scope` 与 `available_scope`、空 `items`，不会回退到旧代或拼接其他代的文档。
- `resume` 输入 `token`（只接受 token 一个字段，重发游标不能更改查询范围）。游标在签发时保存查询定义、评分键锚点和 `issued_release`；续页始终按该凭证**原始发布记录**的索引代与范围执行，即使渠道此后已换版或数据库重启。凭证被撤销或发布记录缺失时按既有错误处理。
- 翻页使用评分键 `(-score, key)` 而非数字下标；`cursor`/`cursor-check`/`cursor-lineage`/`cursor-revoke`/`cursor-audit` 等诊断面的字段不变。
