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

### 行业模板

Compose 将仓库的 templates 目录只读挂载到 API 容器的 /templates。独立运行后端请从源码树启动。加载前检查同名类型，操作对共享数据库生效，管理接口仅应向可信管理员开放。

```bash
curl http://localhost:8000/api/templates
curl -X PUT http://localhost:8000/api/templates/health-commerce
# 仅在不再需要且没有实例或其他关系引用时卸载
curl -X DELETE http://localhost:8000/api/templates/health-commerce
```

加载后类型为 approved，provenance 为 template，owner 为模板名。重复 PUT 不更新已加载版本。归纳与抽取提示词均包含行业中英文名称映射，模型仍能提出新类型。重名冲突或卸载时存在引用会返回 409，整个事务回滚。新增模板请遵循 health-commerce.yaml 的结构，文件名须与 name 一致。
