"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId, API } from "@/lib/api";

export default function SettingsPage() {
  const [org, setOrg] = useState<any>(null);
  useEffect(() => {
    api(`/v1/orgs/${getOrgId()}`).then(setOrg).catch((e) => toast(e.message));
  }, []);
  return (
    <Shell>
      <h1>Settings</h1>
      <p className="sub">Box configuration for {org?.name || "…"}</p>
      <div className="card">
        <table>
          <tbody>
            <tr><th>Organization</th><td>{org?.name}</td></tr>
            <tr><th>Slug</th><td className="mono">{org?.slug}</td></tr>
            <tr><th>Public IP</th><td className="mono">{org?.public_ip || "—"}</td></tr>
            <tr><th>HELO / PTR</th><td className="mono">{org?.helo_hostname || "—"}</td></tr>
            <tr><th>Require verified domain</th><td>{org?.require_verified_domain ? "yes" : "no"}</td></tr>
            <tr><th>API base</th><td className="mono">{API}</td></tr>
            <tr><th>Send endpoint</th><td className="mono">POST {API}/emails</td></tr>
            <tr><th>Campaigns</th><td><a href={org?.listmonk_url} target="_blank" rel="noreferrer">{org?.listmonk_url}</a></td></tr>
          </tbody>
        </table>
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        <h3 style={{ marginBottom: 8 }}>Example send</h3>
        <pre className="val mono" style={{ maxHeight: "none" }}>{`curl -X POST ${API}/emails \\
  -H "Authorization: Bearer re_..." \\
  -H "Content-Type: application/json" \\
  -d '{
    "from": "Hello <hello@yourdomain.com>",
    "to": ["you@example.com"],
    "subject": "Welcome",
    "html": "<p>Hi</p>",
    "text": "Hi"
  }'`}</pre>
      </div>
    </Shell>
  );
}
