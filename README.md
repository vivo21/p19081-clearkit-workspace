# ClearKit 清关申报联调台 · 初始 workspace

本仓库是订单 p19081 的做题者可见初始工作区：只有初始 `clearkit` 工程（28 个工程文件）、题面、本地清关模拟器、离线 Python 依赖与独立 PostgreSQL 启动脚本。**不包含参考解、答案补丁、答案分支、verifier、测试证据、本机数据库口令或本机路径。**

## 固定环境

- Python 3.13.18、FastAPI 0.115.14、SQLAlchemy 2.0.41、Pydantic 2.11.7、Alembic 1.16.2、asyncpg 0.30.0、httpx 0.28.1
- PostgreSQL 17.6
- Node.js 22.23.4、pnpm 11.28.5、React 18.3.1、Vite 5.4.14、TypeScript 5.7.2
- Microsoft Edge 159（页面验证浏览器）

## 启动

以下命令在仓库根目录执行（Git Bash 或等价环境）；把 `PG_BIN` 指向 PostgreSQL 17.6 的 `bin` 目录：

```bash
export PG_BIN=/path/to/postgresql-17/bin
python -m venv .venv
.venv/Scripts/python -m pip install --no-index --find-links wheelhouse -r clearkit/api/requirements.txt

# 启动独立集群，默认 5433；被占用时脚本自动选择空闲端口并写入 .local/pg_port.txt
.venv/Scripts/python scripts/dev_pg.py start

# 读取 .local/pg_dsn.txt 中的随机口令 DSN 并导出（不要提交 .local）
export CLEARKIT_DATABASE_URL="$(tr -d '\r\n' < .local/pg_dsn.txt)"
export CLEARKIT_PLATFORM_URL=http://127.0.0.1:8228
export CLEARKIT_CALLBACK_SECRET=clearkit-sandbox-secret

# 可重复重建数据库
.venv/Scripts/python scripts/reset_db.py
cd clearkit/api
../../.venv/Scripts/python -m alembic upgrade head
../../.venv/Scripts/python -m app.seed clear
```

启动服务（三个终端）：

```bash
# 1) 本地清关平台模拟器，仓库根目录
.venv/Scripts/python -m uvicorn simulator.app:app --host 127.0.0.1 --port 8228

# 2) 后端，clearkit/api 目录
../../.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8227

# 3) 前端，clearkit/web 目录
pnpm install --ignore-scripts --frozen-lockfile
pnpm build
pnpm preview --host 127.0.0.1 --port 5180
```

打开 `http://127.0.0.1:5180`。页面、接口、数据种子与验收描述见 `TASK.md`。

## 数据与合规

数据固定 `SEED=20261227`：6 个虚构关区、200 个合成商品编码、1500 份合成申报单与 4000 条历史回执。没有真实企业、个人、生产订单或真实凭证。初始工程的实现缺口与目标行为以 `TASK.md` 为准。
