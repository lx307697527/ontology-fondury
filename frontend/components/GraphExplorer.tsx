"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import cytoscape, { Core, NodeSingular } from "cytoscape";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

// 类型 → 稳定色板（暗色主题下可读）。新增类型自动落到回退色。
const TYPE_PALETTE: Record<string, string> = {
  product: "#3b6ef6",
  ingredient: "#2aa198",
  factory: "#b58900",
  certificate: "#6c71c4",
  client: "#cb4b16",
  influencer: "#d33682",
  compliance_script: "#859900",
  compliance_violation: "#dc322f",
  batch: "#268bd2",
  quality_report: "#b58900",
  raw_material: "#2aa198",
  customer_complaint: "#cb4b16",
  live_session: "#d33682",
  cooperation_contract: "#6c71c4",
  script_review: "#859900",
};
const FALLBACK_COLOR = "#5b6478";

type GraphNode = { id: string; title: string; object_type_name: string; provenance: string };
type GraphEdge = { id: string; source: string; target: string; link_type_name: string };
type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

type Neighbor = {
  link_type_name: string;
  direction: "out" | "in";
  object: { id: string; title: string; object_type_name: string; provenance: string; confidence: number };
};
type ObjectDetail = {
  id: string;
  title: string;
  object_type_name: string;
  properties: Record<string, string>;
  provenance: string;
  confidence: number;
  sources: { id: string; filename: string; seq: number; text: string; missing?: boolean }[];
  neighbors: Neighbor[];
};

function colorFor(type: string) {
  return TYPE_PALETTE[type] || FALLBACK_COLOR;
}

export default function GraphExplorer() {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const request = useRef<AbortController | null>(null);
  const [kind, setKind] = useState("");
  const [badge, setBadge] = useState("");
  const [search, setSearch] = useState("");
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<ObjectDetail | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [types, setTypes] = useState<Record<string, string>>({});

  const loadDetail = useCallback(async (nodeId: string, fallbackType: string) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setSelected(null);
    setDetailBusy(true);
    try {
      const get = async (path: string) => {
        const resp = await fetch(API_BASE + path, { signal: controller.signal });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      };
      const [detail, sources] = await Promise.all([
        get("/api/objects/" + nodeId), get("/api/documents/sources/" + nodeId),
      ]);
      if (controller.signal.aborted) return;
      detail.sources = sources;
      // 后端旧版本可能不返回 object_type_name，用图里已知的回退
      if (!detail.object_type_name) detail.object_type_name = fallbackType;
      setSelected(detail);
    } catch (e) {
      if (controller.signal.aborted) return;
      setError(`加载节点详情失败：${e instanceof Error ? e.message : String(e)}`);
    } finally {
      if (!controller.signal.aborted) setDetailBusy(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    fetch(`${API_BASE}/api/objects/graph`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((graph: Graph) => {
        if (cancelled || !ref.current) return;
        const typeMap: Record<string, string> = {};
        graph.nodes.forEach((n) => {
          if (n.object_type_name) typeMap[n.object_type_name] = colorFor(n.object_type_name);
        });
        setTypes(typeMap);
        const cy = cytoscape({
          container: ref.current,
          elements: [
            ...graph.nodes.map((n) => ({
              data: { id: n.id, label: n.title, badge: n.provenance, type: n.object_type_name, color: colorFor(n.object_type_name) },
            })),
            ...graph.edges.map((e) => ({
              data: { id: e.id, source: e.source, target: e.target, label: e.link_type_name },
            })),
          ],
          style: [
            {
              selector: "node",
              style: {
                label: "data(label)",
                "font-size": 10,
                color: "#aeb7cc",
                "background-color": "data(color)",
                width: 22,
                height: 22,
                "border-width": 0,
                "text-valign": "bottom",
                "text-margin-y": 4,
              },
            },
            {
              selector: "node:selected",
              style: { "border-width": 3, "border-color": "#e6e8ee" },
            },
            {
              selector: "edge",
              style: {
                width: 1,
                "line-color": "#3a4358",
                "target-arrow-color": "#3a4358",
                "target-arrow-shape": "triangle",
                "curve-style": "bezier",
                label: "data(label)",
                "font-size": 8,
                color: "#5b6478",
                "text-rotation": "autorotate",
              },
            },
          ],
          hideEdgesOnViewport: graph.nodes.length >= 200,
          layout: graph.nodes.length >= 200 ? { name: "grid", padding: 24 } : { name: "cose", animate: false, padding: 24, idealEdgeLength: 80 },
        });
        cyRef.current = cy;
        cy.on("tap", "node", (evt: { target: NodeSingular }) => {
          const node = evt.target;
          loadDetail(node.id(), node.data("type"));
        });
        setLoading(false);
      })
      .catch((e) => {
        if (cancelled) return;
        setError(`加载图谱失败：${e instanceof Error ? e.message : String(e)}`);
        setLoading(false);
      });
    return () => {
      cancelled = true;
      request.current?.abort();
      cyRef.current?.destroy();
      cyRef.current = null;
    };
  }, [loadDetail]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || loading) return;
    request.current?.abort();
    setDetailBusy(false);
    setSelected(null);
    const query = search.trim().toLowerCase();
    const matches = cy.nodes().filter(n =>
      (!kind || n.data("type") === kind) &&
      (!badge || n.data("badge") === badge) &&
      n.data("label").toLowerCase().includes(query)
    );
    cy.batch(() => {
      cy.nodes().unselect().style("display", "none");
      matches.style("display", "element");
    });
    if (matches.length) cy.fit(matches, 36);
    setCount(matches.length);
  }, [loading, kind, badge, search]);

  const legendTypes = Object.keys(types);

  return (
    <div className="graph-wrap">
      <div className="graph-canvas-wrap">
        <div className="graph-filters">
          <input aria-label="搜索节点" placeholder="搜索节点" value={search} onChange={e => setSearch(e.target.value)} />
          <select aria-label="对象类型" value={kind} onChange={e => setKind(e.target.value)}>
            <option value="">全部类型</option>
            {legendTypes.map(t => <option key={t}>{t}</option>)}
          </select>
          <select aria-label="来源" value={badge} onChange={e => setBadge(e.target.value)}>
            <option value="">全部来源</option>
            {["human", "llm", "llm_approved"].map(t => <option key={t}>{t}</option>)}
          </select>
          <span role="status">{count} 个节点</span>
        </div>
        {loading && <p className="status">加载图谱中…</p>}
        {error && <p className="status" style={{ color: "#dc322f" }}>{error}</p>}
        <div id="graph" ref={ref} />
      </div>
      <div className="graph-side">
        <div className="legend">
          <h3>类型图例</h3>
          {legendTypes.length === 0 && <p className="status">无节点</p>}
          <ul>
            {legendTypes.map((t) => (
              <li key={t}>
                <span className="dot" style={{ background: types[t] }} />
                {t}
              </li>
            ))}
          </ul>
        </div>
        <div className="detail">
          <h3>节点详情</h3>
          {!selected && <p className="status">点击节点查看详情与邻居</p>}
          {selected && (
            <>
              {detailBusy && <p className="status">加载中…</p>}
              <p className="detail-title">{selected.title}</p>
              <p className="status">
                类型：<strong>{selected.object_type_name || "—"}</strong> · 来源：
                <span className={`badge ${selected.provenance}`}>{selected.provenance}</span> · 置信 {selected.confidence.toFixed(2)}
              </p>
              {Object.keys(selected.properties).length > 0 && (
                <table>
                  <tbody>
                    {Object.entries(selected.properties).map(([k, v]) => (
                      <tr key={k}>
                        <th>{k}</th>
                        <td>{String(v)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <h4>原文片段（{selected.sources.length}）</h4>
              {selected.sources.map(source => source.missing ?
                <p key={source.id}>片段已失效 · {source.id}</p> :
                <details key={source.id}>
                  <summary>{source.filename} · 第 {source.seq + 1} 段</summary>
                  <p>{source.text}</p>
                </details>
              )}
              <h4>邻居（{selected.neighbors.length}）</h4>
              <ul className="neighbors">
                {selected.neighbors.map((n, i) => (
                  <li key={i}>
                    <span className="dir">{n.direction === "out" ? "→" : "←"}</span>
                    <span className="lt">{n.link_type_name}</span>
                    <span className="nt">{n.object.title}</span>
                    <span className="status"> {n.object.object_type_name || ""}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
