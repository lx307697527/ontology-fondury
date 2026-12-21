"use client";

import { useCallback, useEffect, useState } from "react";
import GraphExplorer from "@/components/GraphExplorer";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

type Doc = { id: string; filename: string; status: string };
type ObjectType = { id: string; name: string; display_name: string; status: string; provenance: string };

export default function Home() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [types, setTypes] = useState<ObjectType[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  const refresh = useCallback(async () => {
    const [docsResp, typesResp] = await Promise.all([
      fetch(`${API_BASE}/api/documents`).then((r) => r.json()).catch(() => []),
      fetch(`${API_BASE}/api/ontology/object-types`).then((r) => r.json()).catch(() => []),
    ]);
    setDocs(docsResp);
    setTypes(typesResp);
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function upload(file: File) {
    if (busy) return;
    setBusy("upload");
    setMessage("上传中…");
    const form = new FormData();
    form.append("file", file);
    try {
      const base = API_BASE + "/api/documents";
      const uploaded = await fetch(base, { method: "POST", body: form });
      if (!uploaded.ok) throw new Error("上传失败");
      const doc = await uploaded.json();
      if (doc.status === "failed") throw new Error(doc.error || "解析失败");
      const url = base + "/" + doc.id;
      const started = await fetch(url + "/process", { method: "POST" });
      if (!started.ok) throw new Error("无法开始处理，请检查文件内容");
      setMessage("已上传，正在处理…");
      for (let i = 0; i < 300; i++) {
        await new Promise(resolve => setTimeout(resolve, 2000));
        const response = await fetch(url + "/progress", { cache: "no-store" });
        if (!response.ok) throw new Error("进度读取失败，请刷新");
        const result = await response.json();
        if (result.status === "failed") throw new Error("处理失败，请检查文档或模型连接");
        if (result.status === "processed") {
          setMessage(file.name + " · 写入对象 " + result.objects + "，关系 " + result.links + "，失败片段 " + result.failed);
          return;
        }
        setMessage(result.stage === "extraction" ? "正在抽取对象和关系…" : "正在归纳本体…");
      }
      setMessage("后台仍在处理，稍后请刷新");
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(null);
      refresh();
    }
  }

  return (
    <main>
      <h1>ontology-fondry</h1>
      <p className="subtitle">上传企业文档 → LLM 自动建本体和图谱 → 审核 → API / AI 应用消费 · <a href="/review">审核队列 →</a></p>

      <div className="panel">
        <h2>文档接入</h2>
        <div className="row drop" onDragOver={e => e.preventDefault()}
          onDrop={e => { e.preventDefault(); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]); }}>
          拖入单个文档或
          <input
            type="file"
            accept=".txt,.md,.pdf,.docx"
            onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
            disabled={busy === "upload"}
          />
          {busy && <progress aria-label="处理中" />}
          <button onClick={refresh}>刷新</button>
        </div>
        {message && <p className="status">{message}</p>}
        {docs.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>文件</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {docs.map((d) => (
                <tr key={d.id}>
                  <td>{d.filename}</td>
                  <td>{d.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="panel">
        <h2>本体（object types）</h2>
        {types.length === 0 && <p className="status">还没有本体，上传第一份文档开始。</p>}
        {types.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>标识</th>
                <th>名称</th>
                <th>状态</th>
                <th>来源</th>
              </tr>
            </thead>
            <tbody>
              {types.map((t) => (
                <tr key={t.id}>
                  <td>{t.name}</td>
                  <td>{t.display_name}</td>
                  <td>{t.status}</td>
                  <td>
                    <span className={`badge ${t.provenance}`}>{t.provenance}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="panel">
        <h2>知识图谱</h2>
        <GraphExplorer />
      </div>
    </main>
  );
}
