# MCP 客户端挂载配置

W3 的 MCP endpoint 以 **stdio** 暴露，外部 LLM 客户端挂载后即可把图谱当作工具集调用。工具：`list_object_types` / `list_link_types` / `search_objects(q, type_name?, limit?)` / `get_object_detail(object_id)` / `get_object_neighbors(object_id, depth?, link_type?, provenance?, limit?)`。

## 前置

- db 容器在跑：`docker compose up -d db`
- backend 依赖已装（含 fastmcp）：`cd backend && .venv/bin/pip install -e .`

## 通用：先验证 server 可起

```bash
cd backend && .venv/bin/python -m app.mcp_main
# 阻塞在 stdin 等待 JSON-RPC 即正常（stdio 协议）
```

或跑可复现演示脚本（不依赖外部 LLM）：

```bash
cd backend && .venv/bin/python ../scripts/mcp_demo.py
```

## Claude Desktop

`~/Library/Application Support/Claude/claude_desktop_config.json`：

```json
{
  "mcpServers": {
    "ontology-fondry": {
      "command": "/Users/liuxing/ontology-fondury/backend/.venv/bin/python",
      "args": ["-m", "app.mcp_main"],
      "cwd": "/Users/liuxing/ontology-fondury/backend"
    }
  }
}
```

重启 Claude Desktop，工具应出现在工具列表。问例：「褪黑素软糖用了哪些原料？有哪些达人推广？合规话术分级？」

## opencode

opencode 的 MCP 配置（`opencode.json` 或 `~/.config/opencode/opencode.json` 的 `mcp` 节）：

```json
{
  "mcp": {
    "ontology-fondry": {
      "type": "local",
      "command": ["/Users/liuxing/ontology-fondury/backend/.venv/bin/python", "-m", "app.mcp_main"],
      "cwd": "/Users/liuxing/ontology-fondury/backend"
    }
  }
}
```

> opencode 的 local MCP 即 stdio。command 为数组，首项是解释器，`-m app.mcp_main` 让包以模块方式启动（相对 import 正确）。

## Cursor

`.cursor/mcp.json`（项目根）：

```json
{
  "mcpServers": {
    "ontology-fondry": {
      "command": "/Users/liuxing/ontology-fondury/backend/.venv/bin/python",
      "args": ["-m", "app.mcp_main"],
      "cwd": "/Users/liuxing/ontology-fondury/backend"
    }
  }
}
```

## 演示问答（W3 DoD）

挂载后向客户端提问，验证工具链被正确调用：

1. 「褪黑素软糖用了哪些原料？」→ 客户端应调 `search_objects(q="褪黑素")` 找到产品对象，再 `get_object_detail` 遍历邻居（`contains_ingredient` 之类 link_type）。
2. 「有哪些达人推广？」→ `get_object_detail` 邻居（`promoted_by` 之类）。
3. 「合规话术分级？」→ `search_objects` 找话术/合规对象，`get_object_detail` 看分级属性或邻居。

截图/录屏落 `docs/demo/w3-mcp/`（人工产出，testplan 明确不自动化）。

### 两跳查询

向客户端提问「睡眠研究所·老周推广的产品中，有哪些原料？」。先用 search_objects 搜索达人，再把返回的 ID 传给 get_object_neighbors，设置 depth=2。根据 parent_id 拼接路径，按 direction 判断边的方向。示例手册中有一条路径为老周 → 褪黑素软糖 → 柠檬酸。回答时保留每个对象的 provenance，llm 代表尚未人工确认。

默认 1 跳、200 条关系，最多 5 跳、1000 条。link_type 和 provenance 在每一跳生效，跨不同关系时留空。结果只保留通往下一层的边，达到上限时可能不完整。

独立 stdio 客户端验证可在 backend 目录运行 `python -m pytest -s tests/test_mcp_neighbors.py`。仅使用隔离 PostgreSQL 实例，测试夹具会重建本地 fondry_test 库的表。测试按手册标注两条关系，验证协议、路径和徽章，不依赖模型密钥，不评估模型自主选工具的能力。
