"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function DashboardPage() {
  const [org, setOrg] = useState<any>(null);
  const [stats, setStats] = useState<any>(null);

  useEffect(() => {
    const orgId = getOrgId();
    if (!orgId) return;
    Promise.all([api(`/v1/orgs/${orgId}`), api(`/v1/orgs/${orgId}/stats`)])
      .then(([o, s]) => { setOrg(o); setStats(s); })
      .catch((e) => toast(e.message));
  }, []);

  return (
    <Shell>
      <h1>Dashboard</h1>
      <p className="sub">
        {org ? (
          <>
            <strong>{org.name}</strong> · plan {org.subscription?.plan?.name || "—"} · IP{" "}
            <span className="mono">{org.public_ip || "not set"}</span>
          </>
        ) : "Loading…"}
      </p>
      <div className="grid">
        <div className="card"><h3>Domains</h3><div className="big">{stats?.domains ?? "—"}</div></div>
        <div className="card"><h3>Messages</h3><div className="big">{stats?.total ?? "—"}</div></div>
        <div className="card"><h3>Sends this month</h3>
          <div className="big">{org ? `${org.sends_this_month} / ${org.monthly_send_limit}` : "—"}</div>
        </div>
        <div className="card"><h3>API keys</h3><div className="big">{stats?.api_keys ?? "—"}</div></div>
      </div>
      <div className="card">
        <h3 style={{ marginBottom: 10 }}>Stream isolation</h3>
        <p className="help">
          Use <strong>transactional</strong> domains for receipts/resets and <strong>marketing</strong> domains for newsletters.
          Both share this box IP; separate From domains protect reputation.
        </p>
        <div className="row" style={{ marginTop: 12 }}>
          <a className="badge ok" href="/domains">Manage domains</a>
          <a className="badge" href={org?.listmonk_url || "#"} target="_blank" rel="noreferrer">Campaigns (listmonk) ↗</a>
        </div>
      </div>
    </Shell>
  );
}
