# ontology-fondury

> Palantir 收几百万让人手工建的 ontology，我们让 LLM 一天建出来。

LLM 原生的企业知识图谱平台：上传企业文档 → LLM 自动归纳本体（object types / link types）并抽取实例构建图谱 → 通过图浏览、REST API、MCP 工具供人与 AI 应用消费。所有 LLM 产物带来源徽章（`llm` / `llm_approved` / `human`），人工审核升级可信度——治理与可信是护城河。

## 架构

```
文档(txt/md/pdf/docx) → 解析分块 → LLM 本体归纳 ─┬→ object_types ─→ objects
                                                └→ link_types   ─→ links
                                                        ↓
                            图可视化 / REST API / MCP tools ← 审核队列(来源徽章)
```

本体模型采用 Palantir Foundry 三原语的简化版（Object Type / Link Type；Action Type 留 Phase 2），绑定活数据、带置信度与来源追溯，不使用 RDF/OWL 作为内核。

## 快速启动

```bash
cp backend/.env.example backend/.env   # 填 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
ln -sf backend/.env .env               # docker compose 只认根目录 .env，软链共用一份
docker compose up --build              # db :5432, api :8000, web :3000
# API 文档: http://localhost:8000/docs
```

本地裸跑后端：

```bash
cd backend && pip install -e ".[dev]" && uvicorn app.main:app --reload
```

## 目录

```
backend/   FastAPI + SQLAlchemy + PostgreSQL；app/modules/ 内为 LLM 管线（services）与路由（api）
frontend/  Next.js 15 + Cytoscape.js 图浏览
docs/      PLAN.md — 一个月执行计划（范围、分工、周里程碑）
ops/       治理：specs（规格三件套）/ backlog（交付账本）/ incidents（事故台账）
samples/   演示用企业文档
```

📖 文档与路线图见 [Wiki](https://github.com/lx307697527/ontology-fondury/wiki) · 开发任务见 [Issues](https://github.com/lx307697527/ontology-fondury/issues)

## 试用流程

1. `POST /api/documents` 上传一份企业文档（如产品说明、规章制度）
2. `POST /api/documents/{id}/process` 触发 LLM 归纳 + 抽取
3. `GET /api/ontology/object-types` 看本体草案 → `POST /api/review/object_type/{id}/approve` 审核
4. `GET /api/objects/graph` 拿图谱在前端可视化，或让 AI 应用走 REST/MCP 查询

### 查询审核历史

```bash
curl -G http://localhost:8000/api/review/audit-logs \
  --data-urlencode 'entity=object_type' --data-urlencode 'actor=chen' \
  --data-urlencode 'start=2026-01-01T00:00:00+08:00' --data-urlencode 'limit=20'
```

仅返回 approve 和 reject，按时间从新到旧排列。actor、entity、entity_id 可组合精确匹配。start 含边界，end 不含边界，均需指定时区，响应时间为 UTC。offset 从 0 开始，limit 默认 50，最大 200。审核备注见 detail.comment。actor 沿用审核请求中填写的姓名，未做身份认证，接口仅适用于可信环境。
