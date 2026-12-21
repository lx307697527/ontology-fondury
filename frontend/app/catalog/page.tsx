"use client";

import { useEffect, useState } from "react";

const api = (process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000") + "/api/ontology/";
type Property = { name: string; display_name: string; dtype: string; description?: string };
type Entry = {
  id: string; name: string; display_name: string; description: string; status: string;
  properties?: Property[]; source_object_type_id?: string; target_object_type_id?: string;
};

async function request(path: string, options?: RequestInit) {
  const response = await fetch(api + path, options);
  if (!response.ok) {
    const body = await response.json();
    throw new Error(typeof body.detail === "string" ? body.detail : "请检查标识和属性格式");
  }
  return response.json();
}

export default function Catalog() {
  const [objects, setObjects] = useState<Entry[]>([]);
  const [links, setLinks] = useState<Entry[]>([]);
  const [editing, setEditing] = useState<Entry>();
  const [relation, setRelation] = useState(false);
  const [fields, setFields] = useState<Property[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true);

  async function refresh() {
    const [a, b] = await Promise.all([request("object-types"), request("link-types")]);
    setObjects(a);
    setLinks(b);
  }
  useEffect(() => { refresh().catch(e => setMessage(e.message)).finally(() => setBusy(false)); }, []);

  function edit(link: boolean, item?: Entry) {
    setRelation(link);
    setEditing(item);
    setFields(item?.properties || []);
    setMessage("");
    window.scrollTo(0, 0);
  }

  async function save(form: HTMLFormElement) {
    const data = Object.fromEntries(new FormData(form));
    if (!relation && new Set(fields.map(f => f.name)).size !== fields.length) {
      setMessage("属性标识不能重复");
      return;
    }
    setBusy(true);
    try {
      await request((relation ? "link-types" : "object-types") + (editing ? "/" + editing.id : ""), {
        method: editing ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(relation ? data : { ...data, properties: fields }),
      });
      form.reset();
      edit(relation);
      setMessage("已保存");
      await refresh();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }

  const title = (id?: string) => objects.find(o => o.id === id)?.display_name || id;
  return <main className="catalog">
    <h1>本体目录</h1>
    <div className="row">
      <button disabled={busy} onClick={() => edit(false)}>新建对象类型</button>
      <button disabled={busy} onClick={() => edit(true)}>新建关系类型</button>
    </div>
    <form className="panel" key={editing?.id || String(relation)}
      onSubmit={e => { e.preventDefault(); save(e.currentTarget); }}>
      <h2>{editing ? "编辑" : "新建"}{relation ? "关系" : "对象"}类型</h2>
      <div className="row">
        <label>标识 <input readOnly={busy} name="name" disabled={!!editing} defaultValue={editing?.name}
          required pattern="[a-z][a-z0-9_]{1,79}" placeholder="如 product" /></label>
        <label>名称 <input name="display_name" required defaultValue={editing?.display_name} /></label>
        <label>说明 <input name="description" defaultValue={editing?.description} /></label>
      </div>
      {relation && !editing && ["source", "target"].map((side, i) =>
        <label key={side}>{i ? "目标" : "起点"} <select required name={side + "_object_type_id"}>
          <option value="">选择对象类型</option>
          {objects.map(o => <option key={o.id} value={o.id}>{o.display_name}</option>)}
        </select></label>)}
      {!relation && <>
        {fields.map((f, i) => <div key={i} className="row">
          {(["name", "display_name", "dtype"] as const).map((key, j) =>
            <label key={key}>{["属性标识","属性名","数据类型"][j]} <input value={f[key]} required={key !== "display_name"}
              onChange={e => setFields(fields.map((v, n) => n === i ? {...v, [key]: e.target.value} : v))} /></label>)}
          <button type="button" onClick={() => setFields(fields.filter((_, n) => n !== i))}>移除属性</button>
        </div>)}
        <button type="button" onClick={() => setFields([...fields, {name:"", display_name:"", dtype:"string"}])}>添加属性</button>
      </>}
      <button disabled={busy}>保存</button>
      <span role="status">{message}</span>
    </form>
    {[objects, links].map((items, i) => <section className="panel" key={i}>
      <h2>{i ? "关系类型" : "对象类型"} · {items.length}</h2>
      {items.map(item => <article key={item.id}>
        <div className="row"><strong>{item.display_name}</strong> {item.name}
          <span className="badge">{item.status}</span>
          <button disabled={busy} onClick={() => edit(!!i, item)}>编辑</button>
        </div>
        <p>{item.description}</p>
        {i ? <p>{title(item.source_object_type_id)} → {title(item.target_object_type_id)}</p> :
          <details><summary>属性定义</summary><pre>{JSON.stringify(item.properties, null, 2)}</pre></details>}
      </article>)}
    </section>)}
  </main>;
}
