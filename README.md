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

`serve` 默认绑定 `127.0.0.1:8080`。`GET /routes` 列出操作，`POST /api/report` 等请求使用同样的 JSON，`GET /healthz` 检查本地数据库。CLI `call --help` 也会列出操作。数据模型见 `docs/SPEC.md`。

## 可选容器

```sh
docker compose up --build -d
curl http://localhost:21295/healthz
docker compose down
```
