# 每周抽取评估

在 backend 目录安装开发依赖并配置 LLM_BASE_URL、LLM_MODEL 和 LLM_API_KEY。运行以下命令会将 20 条公开样本逐条提交给配置的模型，可能产生费用。

```sh
python -m eval.score_instances
# 下次用前一次的实际报告路径作基准
python -m eval.score_instances --baseline eval/reports/instances-时间戳.json
```

样本来自 Microsoft PowerToys 和 VS Code 的公开 CODEOWNERS 文件。ownership.jsonl 每行提供固定版本的 GitHub blob URL、原始行号、原文和标注。标注只表示单行显式声明，不推断完整规则覆盖后的所有权。第一个字段标为 path，后续账号或团队标为 owner，每个负责人对应一条从路径指向账号的 owned_by 关系。

评估调用生产抽取方法 extract_instances，固定类型定义，不写业务库。对象按类型和标题匹配，关系按有向三元组匹配，保留大小写。逐条去重后汇总 TP、FP、FN，分别计算对象和关系的微平均精确率与召回率。分母为零记零。两类均完全匹配才算该条通过。失败样本按空预测计分，写报告后以非零状态退出。

报告记录 UTC 时间、模型、生产提示词版本、样本与评估定义指纹及各条误报漏报。基准指纹相同才计算通过率差。原有 python eval/run_eval.py 继续评估类型归纳，两套结果分开比较。离线单测只核对标注和计分，不代表真实模型成绩。
