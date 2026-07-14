"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function BillingPage() {
  const [plans, setPlans] = useState<any[]>([]);
  const [org, setOrg] = useState<any>(null);
  useEffect(() => {
    Promise.all([api("/v1/plans"), api(`/v1/orgs/${getOrgId()}`)])
      .then(([p, o]) => { setPlans(p.data || []); setOrg(o); })
      .catch((e) => toast(e.message));
  }, []);

  async function upgrade(planId: string) {
    try {
      const r = await api(`/v1/orgs/${getOrgId()}/billing/checkout?plan_id=${planId}`, { method: "POST" });
      if (r.mode === "stripe" && r.checkout_url) window.location.href = r.checkout_url;
      else {
        toast(r.message || "Plan updated");
        const o = await api(`/v1/orgs/${getOrgId()}`);
        setOrg(o);
      }
    } catch (e: any) {
      toast(e.message);
    }
  }

  return (
    <Shell>
      <h1>Billing</h1>
      <p className="sub">
        Pricing is <strong>per box</strong> — one dedicated stack for your agency (this deployment), not per email.
        Current plan: <strong>{org?.subscription?.plan?.name || "—"}</strong>
      </p>
      <div className="grid">
        {plans.map((p) => (
          <div className="card" key={p.id}>
            <h3>{p.name}</h3>
            <div className="big">{p.price_display}</div>
            <p className="help" style={{ marginTop: 8 }}>
              {p.domain_limit} domains · {p.monthly_send_limit.toLocaleString()} sends/mo
            </p>
            <button
              className="primary"
              style={{ marginTop: 12 }}
              onClick={() => upgrade(p.id)}
              disabled={org?.subscription?.plan?.id === p.id}
            >
              {org?.subscription?.plan?.id === p.id ? "Current" : "Select"}
            </button>
          </div>
        ))}
      </div>
      <div className="card help">
        A box includes KumoMTA, listmonk campaigns, domain DNS/DKIM, API keys, webhooks, and this dashboard —
        single-tenant for your agency. Extra domains beyond plan limits require an upgrade.
      </div>
    </Shell>
  );
}
