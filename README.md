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

### 保健食品话术初筛 v0

使用 health-commerce 模板中的已审核 product 对象 ID。以下演示使用虚构产品和受限成分，结果见 [报告样例](docs/demo/compliance-v0.json)，其中 ID 来自临时测试库。

```bash
curl -s http://localhost:8000/api/compliance/check -H 'Content-Type: application/json' \
  -d '{"product_id":"替换成产品ID","market":"eu","script":"这是最佳选择。治疗失眠，比药物更安全！"}'
```

初筛按句标出绝对化、治疗宣称和药物比较。整段话术另核对已审核的 contains_ingredient 和 certified_by 关系，restricted_markets 使用逗号分隔的市场代码（如 eu,us）。缺失证据需补查，资质编号存在不等于证照有效。样例台账是演示依据，关键词可能命中警示或否定句，初筛不能替代法务审核。

可在请求中显式设置 `"use_llm":true`，将话术和规则名提交给已配置模型补查改写。模型引用须逐字匹配原句，调用失败或引用无效返回 502。默认只运行本地检查。
