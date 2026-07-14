"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function WebhooksPage() {
  const [rows, setRows] = useState<any[]>([]);
  const [url, setUrl] = useState("https://example.com/webhooks/kumo");

  async function load() {
    const d = await api(`/v1/orgs/${getOrgId()}/webhooks`);
    setRows(d.data || []);
  }
  useEffect(() => { load().catch((e) => toast(e.message)); }, []);

  async function create() {
    await api(`/v1/orgs/${getOrgId()}/webhooks`, { method: "POST", body: JSON.stringify({ url }) });
    toast("Webhook added");
    await load();
  }
  async function remove(id: string) {
    await api(`/v1/orgs/${getOrgId()}/webhooks/${id}`, { method: "DELETE" });
    await load();
  }

  return (
    <Shell>
      <h1>Webhooks</h1>
      <p className="sub">Signed events: email.sent, email.bounced, email.failed, …</p>
      <div className="card row" style={{ marginBottom: 14 }}>
        <div className="grow"><label>Endpoint URL</label><input value={url} onChange={(e) => setUrl(e.target.value)} /></div>
        <div style={{ alignSelf: "flex-end" }}><button className="primary" onClick={create}>Add</button></div>
      </div>
      <div className="card">
        <table>
          <thead><tr><th>URL</th><th>Secret</th><th>Events</th><th></th></tr></thead>
          <tbody>
            {rows.map((w) => (
              <tr key={w.id}>
                <td className="mono">{w.url}</td>
                <td className="mono">{w.secret}</td>
                <td className="help">{(w.events || []).join(", ")}</td>
                <td><button className="danger" onClick={() => remove(w.id)}>Delete</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Shell>
  );
}
