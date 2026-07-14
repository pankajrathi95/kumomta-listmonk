"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function ApiKeysPage() {
  const [rows, setRows] = useState<any[]>([]);
  const [created, setCreated] = useState("");
  const [name, setName] = useState("Production");

  async function load() {
    const orgId = getOrgId()!;
    const d = await api(`/v1/orgs/${orgId}/api-keys`);
    setRows(d.data || []);
  }
  useEffect(() => { load().catch((e) => toast(e.message)); }, []);

  async function create() {
    const orgId = getOrgId()!;
    const d = await api(`/v1/orgs/${orgId}/api-keys`, {
      method: "POST",
      body: JSON.stringify({ name, scopes: ["send", "domains:read", "messages:read"] }),
    });
    setCreated(d.key);
    toast("Key created — copy it now");
    await load();
  }

  async function revoke(id: string) {
    const orgId = getOrgId()!;
    await api(`/v1/orgs/${orgId}/api-keys/${id}`, { method: "DELETE" });
    await load();
  }

  return (
    <Shell>
      <h1>API keys</h1>
      <p className="sub">Resend-style keys for POST /emails</p>
      {created && (
        <div className="card" style={{ marginBottom: 14, borderColor: "var(--good)" }}>
          <h3>New key (copy now)</h3>
          <div className="val mono">{created}</div>
        </div>
      )}
      <div className="card row" style={{ marginBottom: 14 }}>
        <div className="grow">
          <label>Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div style={{ alignSelf: "flex-end" }}>
          <button className="primary" onClick={create}>Create key</button>
        </div>
      </div>
      <div className="card">
        <table>
          <thead><tr><th>Name</th><th>Prefix</th><th>Scopes</th><th>Last used</th><th></th></tr></thead>
          <tbody>
            {rows.map((k) => (
              <tr key={k.id}>
                <td>{k.name}{k.revoked && " (revoked)"}</td>
                <td className="mono">{k.prefix}…</td>
                <td className="mono">{(k.scopes || []).join(", ")}</td>
                <td className="mono">{k.last_used_at || "—"}</td>
                <td>{!k.revoked && <button className="danger" onClick={() => revoke(k.id)}>Revoke</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Shell>
  );
}
