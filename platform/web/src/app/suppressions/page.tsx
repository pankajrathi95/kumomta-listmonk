"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function SuppressionsPage() {
  const [rows, setRows] = useState<any[]>([]);
  const [email, setEmail] = useState("");
  async function load() {
    const d = await api(`/v1/orgs/${getOrgId()}/suppressions`);
    setRows(d.data || []);
  }
  useEffect(() => { load().catch((e) => toast(e.message)); }, []);
  async function add() {
    await api(`/v1/orgs/${getOrgId()}/suppressions`, { method: "POST", body: JSON.stringify({ email, reason: "manual" }) });
    setEmail("");
    await load();
  }
  async function remove(id: string) {
    await api(`/v1/orgs/${getOrgId()}/suppressions/${id}`, { method: "DELETE" });
    await load();
  }
  return (
    <Shell>
      <h1>Suppressions</h1>
      <p className="sub">Hard bounces, complaints, and manual blocklist — never re-mail these addresses</p>
      <div className="card row" style={{ marginBottom: 14 }}>
        <div className="grow"><label>Email</label><input value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div style={{ alignSelf: "flex-end" }}><button className="primary" onClick={add}>Add</button></div>
      </div>
      <div className="card">
        <table>
          <thead><tr><th>Email</th><th>Reason</th><th>When</th><th></th></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <td className="mono">{s.email}</td>
                <td>{s.reason}</td>
                <td className="mono">{s.created_at?.slice(0, 19)}</td>
                <td><button className="danger" onClick={() => remove(s.id)}>Remove</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Shell>
  );
}
