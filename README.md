# Quarry 检索验收与日目录

## 本地运行

Python 3.11，标准库。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m quarry --db :memory: demo
PYTHONPATH=src python3 -m quarry bench --rows 2000 --rounds 8
PYTHONPATH=src python3 -m quarry fuzz --seed 7 --rounds 50
```

## 使用小样

从工程根目录执行。CLI JSON 写到标准输出，可以传文件或 stdin。默认数据库为当前目录下的 `quarry.sqlite`。

```sh
export PYTHONPATH=src
python3 -m quarry call register-roster samples/roster.json
python3 -m quarry call register-edition samples/spring-index.json
python3 -m quarry call receive samples/spring-results.json
printf '%s' '{"edition":"spring","cohort":"latency-canary","channel":"reader","release":"spring-day"}' | python3 -m quarry call activate
printf '%s' '{"channel":"reader","query":"atlas","scope":["en","ja"],"limit":1}' | python3 -m quarry call search
```

`serve` 默认绑定 `127.0.0.1:8080`。`GET /routes` 列出操作，`POST /api/report` 等请求使用同样的 JSON，`GET /healthz` 检查本地数据库。CLI `call --help` 也会列出操作。数据模型见 `docs/SPEC.md`，设计取舍见 `docs/DESIGN.md`。

## 验收界限与部分范围发布

`report` 以登记时冻结的探针清单为分母，按语言片区给出 `scheduled`/`observed`/`unobserved`/`hits`，以及缺回执全部不命中（`lower_rate`）和全部命中（`upper_rate`）时的界限。片区的 `commit_status` 为 `committed`（下界仍达 `floor`，可承诺）、`unproven`（尚未证明）、`impossible`（确定无法达标）或 `empty`（清单声明但无探针）。旧的 `hit_rate`/`status` 仍是“已观测探针”口径，保留兼容。

`activate` 默认 `policy="safe"`：一个日目录只发布一个索引代，范围是“证据保证 `committed` 且候选索引确实提供文档”的语言交集。若候选只有部分语言可承诺（例如 `summer-revised` 用 `j1` 的较新修订替换了缺失的 `j2`），默认会把 `summer` 以 `scope=["en"]` 发布：

- `scope=["en"]` 的 `atlas` 查询正常返回 `summer` 的英文文档；
- `scope=["en","ja"]` 不再被新目录覆盖，返回 `status:"scope_unavailable"` 与 `available_scope:["en"]`、空 `items`——不会回退到旧代，也不会拼接两代；
- 激活响应的 `cost` 标明从 `spring-day` 全范围收缩到 `["en"]` 的代价；`timeline` 中 `spring-day` 全范围记录仍在，`restore` 即可恢复双语完整覆盖；
- 没有任何安全可承诺片区时 `activate` 返回 `action:"held"`，当前目录继续可用；传 `"policy":"full"` 可恢复“全部片区达标才发布全范围”的严格门禁（不达标同样 `held` 并列出 `blocked`）。

### 按任务复现两份回执流

```sh
export PYTHONPATH=src
for copy in full revised; do
  db=/tmp/quarry-$copy.sqlite
  python3 -m quarry --db "$db" call register-roster samples/roster.json
  python3 -m quarry --db "$db" call register-edition samples/spring-index.json
  python3 -m quarry --db "$db" call register-edition samples/summer-index.json
  python3 -m quarry --db "$db" call receive samples/spring-results.json
  printf '%s' '{"cohort":"latency-canary","edition":"spring","channel":"reader","release":"spring-day"}' \
    | python3 -m quarry --db "$db" call activate
done
python3 -m quarry --db /tmp/quarry-full.sqlite call receive samples/summer-full.json
python3 -m quarry --db /tmp/quarry-revised.sqlite call receive samples/summer-revised.json
printf '%s' '{"cohort":"latency-canary","edition":"summer"}' | python3 -m quarry --db /tmp/quarry-full.sqlite call report
printf '%s' '{"cohort":"latency-canary","edition":"summer"}' | python3 -m quarry --db /tmp/quarry-revised.sqlite call report
```

`summer-full` 的两个片区都是 `committed`，激活 `summer-day`（带 `"expected":"spring-day"`）得到 `scope=["en","ja"]`；`summer-revised` 的 `ja` 为 `unproven`（`scheduled=2, observed=1, unobserved=1, hits=1`，界限 `1/2..1`），默认激活得到 `scope=["en"]` 与收缩代价。随后分别对两份库执行 `search` 的 `scope=["en"]` 与 `scope=["en","ja"]` 即可核对实际索引代、文档与范围状态。

### 正常换版与翻页延续

先在 `spring-day` 上以 `limit=1` 做双语 `atlas` 查询并保存 `next` 凭证；导入完整的 `summer-full.json` 并以 `"expected":"spring-day"` 激活 `summer-day`；重启（或新开 CLI 进程打开同一 sqlite 文件）后，相同查询的新搜索读到 `summer`，而用原凭证调用 `resume` 仍按 `spring-day` 原始发布继续，保留 `["en","ja"]` 范围与评分键排序进度（`doc-e2 → doc-j1 → doc-j2`）。续页只接受 `token`，不能借重发游标更改范围。回归覆盖见 `tests/test_acceptance_flow.py`。

## 可选容器

```sh
docker compose up --build -d
curl http://localhost:21295/healthz
docker compose down
```
