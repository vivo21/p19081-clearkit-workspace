# ClearKit 清关申报联调台 · 题目说明

> 订单 p19081。客户代发的「FastAPI + React · 接口联调」专家题。题目领域为跨境物流清关申报、平台回执、补资料、税费与日终对账。
> 初始工程在 `clearkit/`；参考解补丁 `solution/fix.patch`；第二正确实现补丁 `alt/fix.patch`；verifier 在 `verifier/`。

## 1. 背景

一个发货系统对接清关服务商时，现有原型能建申报草稿、能收到平台受理号，但联调链路上有五类真实事故：

1. 运营重复点击「提交申报」，同一申报号生成多份申报单；
2. 高价值订单没有按每个关区的单票限额自动拆单，被平台整单退回；
3. 回执入口不校验签名，伪造、篡改、过期或重放的回执可以推进状态；
4. 迟到回执按到达顺序覆盖状态，补资料重提没有推进版本，超时未补不会转拒绝；
5. 税费差异没有留痕，日终对账分不清缺回执、金额差和状态差；平台 429、连续失败、丢回执时没有退避、熔断与轮询补偿。

## 2. 你要做什么

在保留现有页面与接口关系的前提下，把 `clearkit/` 变成一个可重复联调的完整申报台：

- FastAPI 0.115 + SQLAlchemy 2.0 + Pydantic v2 + PostgreSQL 17；
- React 18 + Vite 5 + TypeScript 5，页面申报、台账、详情和状态流可用；
- 申报提交具备服务端幂等、超值自动拆单；
- 回执入口具备 HMAC 验签、时间窗、nonce 防重放、重复回执幂等和原文留档；
- 回执按版本单调推进，拒绝/退运为终态；
- 补资料重提版本递增，超时未补拒绝；
- 税费试算、回执税费差异和日终三类差异对账；
- 429 退避、连续 5 次失败熔断 60 秒、熔断期不打平台、丢回执轮询补齐；
- 状态错误返回 409，输入/业务校验错误返回 422，验签/时间窗/nonce 错误返回 401，平台不可用 502，熔断 503。

## 3. 环境与数据

### 3.1 固定版本

| 组件 | 版本 |
|---|---|
| Python | 3.13.18（最低 3.13） |
| FastAPI | 0.115.14 |
| SQLAlchemy | 2.0.41 |
| Pydantic | 2.11.7 |
| Alembic | 1.16.2 |
| asyncpg | 0.30.0 |
| Uvicorn | 0.35.0 |
| httpx | 0.28.1 |
| pytest | 8.4.2 |
| pytest-asyncio | 1.1.0 |
| Playwright（Python） | 1.51.0 |
| Node.js | 22.23.4 |
| pnpm | 11.28.5 |
| React / ReactDOM | 18.3.1 |
| Vite | 5.4.14 |
| TypeScript | 5.7.2 |
| playwright-core | 1.51.1 |
| PostgreSQL | 17.6 |
| 浏览器 | Microsoft Edge 159（headless，仅作验证浏览器） |

Python 依赖在 `wheelhouse/` 离线安装。`clearkit/web/pnpm-lock.yaml` 固定前端依赖；前端安装用 `pnpm install --ignore-scripts --frozen-lockfile`，esbuild 的可执行文件来自 lockfile 的平台包。

### 3.2 本地服务

- 数据库：`scripts/dev_pg.py` 启独立 PostgreSQL 17.6，默认端口 5433；若 5433 被占用则自动使用下一个空闲端口并写入 `.local/pg_port.txt`。不读取机器默认数据库、默认口令或已有集群。
- 后端：`uvicorn app.main:app --host 127.0.0.1 --port 8227`。
- 清关平台模拟器：`python -m uvicorn simulator.app:app --host 127.0.0.1 --port 8228`。
- 前端：`vite build` 后 `vite preview --host 127.0.0.1 --port 5180`。前端通过构建期 `VITE_API_URL` 指向后端，默认 `http://127.0.0.1:8227`。

### 3.3 合成数据（SEED=20261227）

- 6 个虚构关区：NORTH 北岭、EAST 东澜、SOUTH 南屿、WEST 西岚、CENTRAL 中州、HARBOR 海门；限额依次为 5,000,000 / 6,000,000 / 7,000,000 / 8,000,000 / 4,000,000 / 9,000,000 分。
- 200 个虚构商品编码 `HS-0001` 至 `HS-0200`，税率在 0 / 3% / 5% / 7% / 9% / 13% / 16% / 20% 中轮换，每个编码只在一个关区受限。
- 1500 份历史申报单与 4000 条历史回执，业务日期分布在 2026-12-01 至 2026-12-29。全部名称、编码、金额、订单号与回执正文为合成数据。
- `clearkit/api/app/seed.py` 暴露 `seed_clear(seed=20261227)`；`python -m app.seed clear` 从空库重建。

## 4. 接口契约

应用接口前缀 `/api/v1`。应用错误统一为 HTTP 4xx/5xx + `{"detail":{"code":"...","message":"..."}}`；请求体字段缺失或类型错误由 FastAPI 返回 422。

### 4.1 元数据与税费

- `GET /api/v1/meta/regions` → `{items:[{code,name,max_declared_value_cents}]}`。
- `GET /api/v1/meta/hs-codes` → `{items:[{code,name,tax_rate_bp,restricted_regions}]}`。
- `POST /api/v1/tax/quote`，请求 `{hs_code, declared_value_cents}`；响应 `{hs_code, declared_value_cents, tax_rate_bp, tax_cents}`。税费用整数分计算，`tax_cents = (value_cents × rate_bp + 5000) // 10000`（四舍五入到分）。

### 4.2 申报提交

`POST /api/v1/declarations`

请求字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| submission_no | string(1..64) | 客户端申报号，服务端幂等键 |
| order_no | string(1..64) | 订单号 |
| destination_region_code | string | 目的关区 |
| hs_code | string | 商品编码 |
| declared_value_cents | int > 0 | 整批申报金额，单位分 |
| business_date | date，可选 | 缺省为逻辑当前 UTC 日期 |
| submit | bool，默认 true | false 时只建草稿，不调用平台 |

成功返回 201；幂等重放返回 200：

```json
{
  "submission_no": "SUB-001",
  "receipt_no": "CLR-REC-...",
  "piece_count": 3,
  "status": "submitted",
  "idempotent_replay": false,
  "declarations": []
}
```

`declarations` 的每一项是申报单：`declaration_no`、`submission_no`、`order_no`、`batch_id`、`region_code`、`hs_code`、`business_date`、`piece_no`、`piece_count`、`declared_value_cents`、`status`、`version`、`receipt_no`、`expected_tax_cents`、`platform_tax_cents`、`tax_difference_cents`、`supplement_due_at`、`created_at`、`updated_at`。

规则：

1. 商品编码不存在，或商品编码在目的关区受限，返回 422，且不落申报单。
2. 同一 `submission_no` 与同一请求内容重复提交，返回同一批次、同一受理号，第二次 `idempotent_replay=true`，不重复调用平台、不新增申报单；同号不同内容返回 409。
3. 批次总额超过关区单票限额时，份数 `ceil(total / limit)`；每份金额不超过限额，金额合计严格等于原值。单份申报不拆。每份默认状态为 `submitted`，版本 1。
4. `submit=false` 时批次和申报均为 `draft`、无受理号。`POST /api/v1/declarations/{declaration_no}/submit` 把草稿提交平台；非草稿返回 409。

### 4.3 平台模拟器与提交容错

应用用 `CLEARKIT_PLATFORM_URL` 指向回环模拟器。提交批次时调用 `POST /v1/declarations`，模拟器返回 `{accepted,receipt_no,pieces}`，每个份单有 `declaration_no`、`receipt_no`、`version`、`status`。

- 平台返回 429 时按 `Retry-After` 退避后重试（总尝试次数 3）；恢复后成功，不记失败。
- 平台超时、5xx 或 429 重试耗尽记一次失败并返回 502；失败不回滚已建草稿。
- 连续 5 次失败打开熔断 60 秒；熔断期内新提交返回 503 `platform_circuit_open`，不得发出平台 HTTP 请求；从打开时刻起超过 60 秒再允许调用，成功后清零。
- 模拟器支持注入 `ok`、`429`、`500`、`timeout`、`reject`、一次性脚本、回执状态、以及签名回执的乱序/重复/拒收（见 `simulator/app.py`）。

### 4.4 回执入口

`POST /api/v1/callbacks/customs`，HTTP body 为原始 JSON；头 `X-ClearKit-Signature: sha256=<hex>`。

签名原文是**未经重新序列化的原始 body 字节**，算法 HMAC-SHA256，密钥来自环境变量 `CLEARKIT_CALLBACK_SECRET`（本地 sandbox 默认 `clearkit-sandbox-secret`，不是外部有效凭证）。

回执字段：`event_id`、`declaration_no`、`version`（≥1）、`status`（`submitted`/`inspecting`/`released`/`rejected`/`returned`/`draft`）、`declared_value_cents`、`tax_cents`、`timestamp`（ISO-8601）、`nonce`（8..128）、可选 `business_date`、可选 `supplement_due_at`。

规则：

1. 签名缺失或不等 → 401；不落库、不推进状态。
2. `timestamp` 与逻辑当前时间的绝对差超过 300 秒 → 401。
3. 已见过的 `event_id` 且报文相同 → 返回 200 `duplicate=true`；不新增事件、不重复改状态。
4. 新 `event_id` 复用已见过的 `nonce` → 401。
5. 版本小于当前版本：200 但 `applied=false`、`reason=stale_version`，不回退状态；版本等于当前版本：200、`applied=false`、`reason=duplicate_version`。
6. `released`、`rejected`、`returned` 为终态；终态后更高版本回执也返回 200、`applied=false`、`reason=terminal_state`，不改变最终状态与版本。
7. 合法迁移：`draft→submitted`；`submitted` 或 `inspecting` → `inspecting`/`released`/`rejected`/`returned`。不合法的目标状态返回 200、`applied=false`、`reason=invalid_transition`。
8. `version` 只在 `applied=true` 时被回执版本替换；状态、版本与回执税费字段一起更新。`expected_tax_cents` 按整批当前分片金额和税率重算；`tax_cents != expected_tax_cents` 时写 `tax_differences` 一条记录；`supplement_due_at` 在进入 `inspecting` 且报文提供时写入。
9. 所有通过签名、时间窗和 nonce 检查的回执都保存原始 body 到 `callback_events.raw_body`（含被版本/终态忽略的回执）。`GET /api/v1/callbacks/events/{event_id}` 返回归档原文和状态。

`GET /api/v1/callbacks/events/{event_id}` 返回字段：事件字段 + `raw_body`、`signature`、`source`、`applied`、`outcome`、`received_at`、`business_date`。

### 4.5 补资料与超时

- `POST /api/v1/declarations/{declaration_no}/supplements`，请求 `{documents:[string], note?:string}`。
- 仅 `inspecting` 可补资料，否则 409 `invalid_state`。
- 必交单证为 `invoice`（商业发票）与 `packing_list`（装箱单），缺任一项返回 422 `missing_documents`。
- 成功后新增补件记录，`status=submitted`，`version += 1`。
- `POST /api/v1/maintenance/expire-supplements`（可带 `{now: ISO-8601}`，缺省用逻辑当前时间）把所有 `inspecting` 且 `supplement_due_at <= now` 的申报单转为 `rejected`，`version += 1`；响应 `{expired, declaration_nos}`。

### 4.6 税费与日终对账

- `GET /api/v1/tax-differences?declaration_no=` → 税费差异记录数组，字段 `declaration_no`、`event_id`、`expected_tax_cents`、`callback_tax_cents`、`difference_cents`、`business_date`、`created_at`。
- `GET /api/v1/reconciliation/{business_date}`：
  - 只取 `business_date` 当日、非 `draft` 的申报单；
  - 回执事件按当天、按 `(version, id)` 升序，取每张申报单最后一条为“最新回执”；
  - `missing_receipt`：没有任何回执事件；
  - `amount_difference`：最新回执的 `declared_value_cents` 与申报单 `declared_value_cents` 不同；
  - `status_difference`：最新回执的 `status` 与申报单当前 `status` 不同；
  - 响应 `{business_date, counts:{missing_receipt,amount_difference,status_difference}, items:{...}}`，每个 `items` 数组元素含申报单号、金额、状态和最新回执版本，数组长度必须等于对应计数。

### 4.7 轮询补偿

`POST /api/v1/declarations/{declaration_no}/sync`：从平台 `GET /v1/declarations/{declaration_no}` 拉取最新回执，复用同一状态机与版本规则、记录 `source=poll` 的回执事件，工具返回最新申报单。轮询事件同样保存原始报文 `raw_body`（逐字节保留平台 HTTP 响应原文，不得对已解析 JSON 重新排序或重新序列化），并记录 `version`、`status`、`applied`、`outcome`；轮询回执通过且税费与本地试算不一致时，同样写入 `tax_differences` 并把差异写回申报单。即使回调丢失，也能把状态补齐；终态或旧版本仍不会回退，但无论是否应用都保留该次轮询事件。

### 4.8 列表、详情与逻辑时钟

- `GET /api/v1/declarations?status=&region=&business_date=&limit=&offset=` → `{items,total,limit,offset}`，按最新 id 倒序。
- `GET /api/v1/declarations/{declaration_no}` → 单票详情；不存在 404。
- 所有 `/api/v1` 请求可带 `X-ClearKit-Now: <ISO-8601>` 覆盖逻辑 UTC 时间，供回执时间窗、熔断 60 秒与补资料超时做确定性验证；未带则取真实 UTC 时间。

## 5. 页面要求

`clearkit/web` 使用中文界面（品牌名 ClearKit、商品编码、批次受理号等专名除外）：

- 主视图三栏：新建申报、申报台账、单票详情；显示关区数、商品编码数和筛选结果总数。
- 新建申报表单：申报号、订单号、目的关区、商品编码、申报金额（元，最多两位小数）、业务日期、保存草稿勾选；提交后展示受理号、份数、状态和每份金额；超值拆单展示份数提示。
- 台账：最近 50 条，可按状态和关区筛选；展示中文状态、版本和金额；刷新列表可重新读取。
- 详情：申报号、订单号、关区、编码、金额、版本、受理号、业务日期、试算税费、平台税费、税费差异、补资料截止；草稿提供提交按钮，已申报/查验中提供同步回执按钮，查验中提供补资料重提按钮。
- 受限关区提交展示中文错误且保留已填字段；成功/失败反馈可被 DOM 断言。

## 6. 验证与验收

- `verifier/` 恰好 10 个文件、32 个 pytest 用例，分为：申报提交 6、回执验签与幂等 6、状态机与版本 6、补资料 4、税费与对账 4、限流熔断与回归 6（其中 1 个是真实浏览器页面用例）。
- 基线初始工作区应失败 7 例：申报提交 2/6（幂等、每份限额）、回执验签 1/6（篡改签名）、状态版本 1/6（退运终态）、补资料 1/4（版本递增）、税费对账 1/4（税费差异记录）、熔断回归 1/6（页面详情按钮动作）；其余 25 例通过。
- 参考解与第二正确实现各 32/32 通过；三类规避实现各自落一个定向失败：无服务端幂等、跳过验签、拆单向下截断不校验每份限额。
- verifier 独立启动回环模拟器，每个用例重建表并灌入 6 关区与 200 编码；数据库由 `CLEARKIT_TEST_DSN` 或 `.local/pg_dsn.txt` 指定，不依赖本机默认口令。
- 浏览器用例真实启动 uvicorn + vite preview + Edge，填写表单提交；覆盖「提交这张草稿」「同步回执」「补资料并重提」三个必需详情按钮、同步失败反馈与页面可见状态/版本，并断言对应 API 状态变化。

## 7. 交付物清单（本包）

1. `TASK.md`
2. `trajectory.md`（三轮轨迹）
3. `clearkit/` 初始工程 28 个工程文件
4. 参考解 `clearkit/` 38 个工程文件
5. Alembic 迁移 `clearkit/api/alembic/versions/0001_initial.py` 与 `0002_hardening.py`、`clearkit/api/app/seed.py`
6. 清关平台模拟器 `simulator/app.py`
7. `solution/fix.patch`
8. `verifier/` 10 个文件、32 个用例
9. `run.sh`
10. `SOURCES.md`
11. `EVIDENCE.md`
12. `MANIFEST.sha256`

第二正确实现 `alt/fix.patch`、规避补丁与证据、10 张 UI 截图、原始测试输出都在 `evidence/` 和 `alt/`。初始 workspace 另提供干净公开仓库（见交付正文），其中不包含本包参考解、答案分支、verifier、证据或凭据。

## 8. 运行与自检

在仓库根目录，使用 Git Bash：

```bash
export PG_BIN=/path/to/postgresql-17/bin
export NODE=/path/to/node-22.23.4
export PNPM=/path/to/pnpm
bash run.sh
```

`run.sh` 创建/复用 Python 3.13 虚拟环境，从 `wheelhouse/` 离线安装，启动独立 PostgreSQL 17.6，重置 schema，执行 `alembic upgrade head` 与 `seed_clear`，安装前端 lockfile，然后运行 32 例 verifier。初始工作区预期退出 1（7 failed）；`solution-ref` 或 `alt-ref` 应退出 0（32 passed）。

## 9. 约束

- 不引入真实报关资质、税则库订阅、线上部署或外部生产系统；清关平台由本机回环模拟器替代。
- 数据库必须是 PostgreSQL 17.6；SQLite 不满足验收。
- 不使用真实企业与订单数据，不写入真实凭证；sandbox 共享密钥只用于本地回环。
- 依赖、素材来源与许可证见 `SOURCES.md`；原创内容授权覆盖 AI 模型训练、评测与改写加工。
