# Quarry 设计

检索工程师登记离线探针，运行团队在稳定查询面公布目录。目录单独保留发布历史，以便恢复刚才确认过的部署。

| 子系统 | 数据及职责 | 入口 |
|---|---|---|
| 清单 | 语言分区、探针与预期文档的不可变快照 | `register-roster`, `roster`, `assignments` |
| 回执 | 某模型产出的排名结果及逐探针修订记录 | `receive`, `receipt-trace`, `receipt-progress` |
| 评分 | 观察命中、配对比较、深度诊断 | `report`, `paired-report`, `investigate` |
| 索引 | 密封索引版本及实际可查文档 | `register-edition`, `inventory` |
| 日目录 | 发布历史、审核摘要及活动指针 | `activate`, `timeline`, `restore` |
| 检索 | 目录范围验证、词项排名及摘录 | `preview`, `why`, `excerpt` |
| 翻页 | 保存查询定义及排名位置，支持撤销续页链 | `search`, `resume`, `cursor-revoke` |

同一份 SQLite 文件保存所有工作面的数据。发布在写事务中读取报告、索引内容和当前目录，提交新目录和活动指针。恢复使用活动指针比对，防止值班人员覆盖刚生效的版本。词项匹配对标题和正文评分，同分按文档键排序。续页使用评分键，不使用数字下标。
