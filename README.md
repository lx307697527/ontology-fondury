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

### CSV / Excel 手动导入

先在本体中选择一个已批准的对象类型（包括已安装的模板类型）。例如，产品类型有数值属性 `price`，文件首行为 `SKU,价格`，运行

```bash
curl -N http://localhost:8000/api/tables/import \
  -F "object_type_id=$TYPE_ID" -F 'title_column=SKU' \
  -F 'mapping={"价格":"price"}' -F 'file=@items.csv'
```

支持 UTF-8 CSV 和 XLSX 首个工作表，上传上限 10 MiB，工作簿解压后上限 64 MiB。表头须唯一，映射从列名指向属性名，空属性不写入。编号请用文本列。日期用 ISO 日期，布尔值用 true/false 或 1/0。每行生成一个已批准的 human 节点，不推断关系。同类型按规范化标题去重，保留已有数据或首次出现的行。

响应为逐行 JSON。每 250 行及尾批返回 pending 和累计 processed，只有末行 completed 才代表提交成功，含 inserted 和 skipped。流中 failed 会回滚整次导入，不能仅凭 HTTP 200 判断成功。可用 GET /api/objects/graph?limit=1000 查看图谱。

### 保健食品话术初筛 v0

使用 health-commerce 模板中的已审核 product 对象 ID。以下演示使用虚构产品和受限成分，结果见 [报告样例](docs/demo/compliance-v0.json)，其中 ID 来自临时测试库。

```bash
curl -s http://localhost:8000/api/compliance/check -H 'Content-Type: application/json' \
  -d '{"product_id":"替换成产品ID","market":"eu","script":"这是最佳选择。治疗失眠，比药物更安全！"}'
```

初筛按句标出绝对化、治疗宣称和药物比较。整段话术另核对已审核的 contains_ingredient 和 certified_by 关系，restricted_markets 使用逗号分隔的市场代码（如 eu,us）。缺失证据需补查，资质编号存在不等于证照有效。样例台账是演示依据，关键词可能命中警示或否定句，初筛不能替代法务审核。

可在请求中显式设置 `"use_llm":true`，将话术和规则名提交给已配置模型补查改写。模型引用须逐字匹配原句，调用失败或引用无效返回 502。默认只运行本地检查。

### 行业模板

Compose 将仓库的 templates 目录只读挂载到 API 容器的 /templates。独立运行后端请从源码树启动。加载前检查同名类型，操作对共享数据库生效，管理接口仅应向可信管理员开放。

```bash
curl http://localhost:8000/api/templates
curl -X PUT http://localhost:8000/api/templates/health-commerce
# 仅在不再需要且没有实例或其他关系引用时卸载
curl -X DELETE http://localhost:8000/api/templates/health-commerce
```

加载后类型为 approved，provenance 为 template，owner 为模板名。重复 PUT 不更新已加载版本。归纳与抽取提示词均包含行业中英文名称映射，模型仍能提出新类型。重名冲突或卸载时存在引用会返回 409，整个事务回滚。新增模板请遵循 health-commerce.yaml 的结构，文件名须与 name 一致。

### 查询审核历史

```bash
curl -G http://localhost:8000/api/review/audit-logs \
  --data-urlencode 'entity=object_type' --data-urlencode 'actor=chen' \
  --data-urlencode 'start=2026-01-01T00:00:00+08:00' --data-urlencode 'limit=20'
```

仅返回 approve 和 reject，按时间从新到旧排列。actor、entity、entity_id 可组合精确匹配。start 含边界，end 不含边界，均需指定时区，响应时间为 UTC。offset 从 0 开始，limit 默认 50，最大 200。审核备注见 detail.comment。actor 沿用审核请求中填写的姓名，未做身份认证，接口仅适用于可信环境。

### 对象多跳查询

`GET /api/objects/{id}?depth=2&link_type=supplies&provenance=human&limit=200` 双向广度优先遍历。depth 默认 1，最多 5。limit 限制全部返回关系数，默认 200，最多 1000。每条记录提供 depth、parent_id 和相对父节点的 direction。同层可保留多条最短路径关系，每个节点只展开一次。先取出边再取入边。筛选作用于每跳的关系名和邻居徽章，不限制起点，未命中的节点不会继续展开。

`GET /api/objects/graph?type_name=company&provenance=human&limit=100` 先筛选再按全图度数选取节点（最多 1000），仅返回两端均入选的边。对象列表也支持 provenance，取值为 llm、llm_approved 或 human。

### PR 验证

GitHub Actions 在 PR 和 main 推送上执行三项检查。backend 使用独立 PostgreSQL 16 和 Python 3.12 运行 pytest，frontend 使用 Node 22 执行 npm ci 和生产构建，compose 在干净的 runner 上构建并检查 API 与首页。启动检查使用占位密钥，不调用外部模型。完整演示另见 docs/weekly-report-w4.md。

如需强制合并门禁，仓库管理员可在 main 的规则集中将 backend、frontend、compose 设为必需检查。仅提交工作流不会修改仓库保护规则。

### 浏览图谱

类型、来源徽章和标题搜索可叠加，作用于当前已加载的图谱快照。200 个节点及以上使用网格布局，缩放或平移期间暂时隐藏边。点击节点查看属性、一跳邻居和原文片段。展开文件名可查看原文，文档被删除或重新分块后失效的片段会保留 ID。手动录入的节点可能没有原文。

带货合规演示见 [案例、逐句溯源及复现命令](docs/demo/commerce/README.md)。

### 导出审核报告（JSON）

对已审核的产品执行一次新的初筛，并下载报告。将 product_id 替换为产品对象 ID。

```bash
curl --fail-with-body http://localhost:8000/api/compliance/export \
  -H 'Content-Type: application/json' \
  -d '{"product_id":"替换成产品ID","market":"cn","script":"这是最佳选择。"}' \
  -o audit-report.json
```

请求与 /api/compliance/check 相同，默认不调用模型。OpenAPI 中的 AuditReport 描述返回结构。schema_version 为 1，checked_at 为 UTC。entities 包含产品、审核通过的成分及资质证据和相应关系。sources 按片段 ID 去重，失效来源标记 missing。timeline 按时间正序列出上述实体的通过与驳回记录，操作人为客户端自报值。

报告可能含原文和审核备注，仅在可信环境中使用，分享前请检查敏感信息。每次导出读取当前数据，不是历史快照或签名凭证。PDF 留待后续阶段。
