"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function MessagesPage() {
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => {
    const orgId = getOrgId();
    if (!orgId) return;
    api(`/v1/orgs/${orgId}/messages?limit=100`)
      .then((d) => setRows(d.data || []))
      .catch((e) => toast(e.message));
  }, []);
  return (
    <Shell>
      <h1>Messages</h1>
      <p className="sub">Outbound inject + status from this box</p>
      <div className="card">
        <table>
          <thead>
            <tr><th>When</th><th>From</th><th>To</th><th>Subject</th><th>Stream</th><th>Status</th></tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id}>
                <td className="mono">{m.created_at?.slice(0, 19)}</td>
                <td className="mono">{m.from}</td>
                <td className="mono">{m.to}</td>
                <td>{m.subject}</td>
                <td><span className="badge">{m.stream}</span></td>
                <td><span className={`badge ${m.status === "sent" || m.status === "delivered" ? "ok" : m.status === "failed" || m.status === "bounced" ? "bad" : "warn"}`}>{m.status}</span></td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={6} className="help">No messages yet. Send via POST /emails with an API key.</td></tr>}
          </tbody>
        </table>
      </div>
    </Shell>
  );
}
