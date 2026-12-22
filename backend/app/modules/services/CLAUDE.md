# Services 层

LLM 管线与文本处理。所有外部模型调用只发生在 `llm.py`，所有编排只发生在 `pipeline.py`。

## Key files

- `llm.py` — OpenAI 兼容客户端、induction/extraction 提示词（`PROMPT_VERSION` 递增落库）、`parse_json` 容错解析与重试
- `parsing.py` — txt/md/pdf/docx 文本抽取与滑窗分块（chunk_size/overlap 见 config）
- `pipeline.py` — 管线编排：分块 → schema 归纳与合并 → 逐块实例抽取 → upsert 去重合并；ExtractionRun 审计

## 约定

- 提示词改动必须递增 `PROMPT_VERSION`（v1/v2…），随 ExtractionRun.model 落库
  - v1（2026-08-16）：初版克制建模基线
  - v2（2026-08-16）：修正"克制建模"压掉运营角色/组织单元、造词加业务前缀两类回归——人员角色（mentor/sales_rep/project_manager/technician/adjuster 等）与组织单元（branch/position）独立建型，命名用领域通用规范名（product 而非 health_food）
- objects 按 (object_type_id, title_key) 去重合并属性取并集，links 按三元组唯一
- 错误路径兜底（FEAT-001 层 4）：`llm.py` 客户端 `timeout=120s` + `max_retries=1` + `complete_json` 3 次循环（非法 JSON/网络错均兜底，最终抛 ValueError/RuntimeError）；`pipeline.py` 外层 catch 把任何失败落 `document.failed` + 错误串，induction 硬失败（无可复用本体）前显式落 `ExtractionRun.status=failed` 再抛，降级分支同样落 failed
- 评估集与跑分脚本在 `../../../eval/`（backend/eval，不在本模块地图管辖内）
- `tables.py` — CSV/XLSX 分批读取、属性转换、按对象身份去重和事务写入。

- `compliance.py` — 保健食品 v0 规则、模型引用校验、市场与资质证据。

- `templates.py` — 校验行业 YAML、事务内安装与移除类型，并生成提示词词表。
- audit_export.py 收集产品和证据实体、来源片段及审核时间线，复用现有初筛规则。

### 长文档抽取

pipeline 按 60 个片段一批刷新本体和行业词表，归纳仍使用前 8 个片段。每个片段单独调用模型，沿用 complete_json 的重试策略。超出 60 段会继续处理，耗时和模型费用随片段数量增加。重跑时复用序号与文本都相同的片段 ID。每段的对象与关系在同一事务提交，写入计数按段内唯一身份统计。对象保留多个来源，关系使用最高置信度对应的来源。
