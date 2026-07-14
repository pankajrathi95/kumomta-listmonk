"use client";
import { useEffect, useState } from "react";
import Shell, { toast } from "@/components/Shell";
import { api, getOrgId } from "@/lib/api";

export default function DomainsPage() {
  const [data, setData] = useState<any>(null);
  const [name, setName] = useState("");
  const [stream, setStream] = useState("marketing");
  const [open, setOpen] = useState<string | null>(null);

  async function load() {
    const orgId = getOrgId();
    if (!orgId) return;
    const d = await api(`/v1/orgs/${orgId}/domains`);
    setData(d);
  }

  useEffect(() => {
    load().catch((e) => toast(e.message));
  }, []);

  async function addDomain(e: React.FormEvent) {
    e.preventDefault();
    const orgId = getOrgId()!;
    try {
      await api(`/v1/orgs/${orgId}/domains`, {
        method: "POST",
        body: JSON.stringify({ name, stream }),
      });
      setName("");
      toast("Domain added — publish DNS then Verify");
      await load();
    } catch (e: any) {
      toast(e.message);
    }
  }

  async function verify(id: string) {
    const orgId = getOrgId()!;
    try {
      await api(`/v1/orgs/${orgId}/domains/${id}/verify`, { method: "POST" });
      toast("DNS check complete");
      await load();
    } catch (e: any) {
      toast(e.message);
    }
  }

  async function remove(id: string) {
    if (!confirm("Remove this domain?")) return;
    const orgId = getOrgId()!;
    await api(`/v1/orgs/${orgId}/domains/${id}`, { method: "DELETE" });
    toast("Removed");
    await load();
  }

  return (
    <Shell>
      <h1>Domains</h1>
      <p className="sub">
        Multi-brand / multi-client domains on this box. IP{" "}
        <span className="mono">{data?.public_ip || "—"}</span> · HELO{" "}
        <span className="mono">{data?.helo_hostname || "—"}</span>
      </p>

      <form className="card" onSubmit={addDomain}>
        <h3 style={{ marginBottom: 12 }}>Add domain</h3>
        <div className="row">
          <div className="grow">
            <label>Domain</label>
            <input placeholder="clientbrand.com" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div style={{ minWidth: 180 }}>
            <label>Stream</label>
            <select value={stream} onChange={(e) => setStream(e.target.value)}>
              <option value="marketing">marketing (campaigns)</option>
              <option value="transactional">transactional (app mail)</option>
            </select>
          </div>
          <div style={{ alignSelf: "flex-end" }}>
            <button className="primary" type="submit">Add + generate DKIM</button>
          </div>
        </div>
        <p className="help" style={{ marginTop: 10 }}>
          Marketing and transactional streams should use different domains/subdomains so a campaign never burns password-reset mail.
        </p>
      </form>

      <div className="card" style={{ marginTop: 14 }}>
        <h3 style={{ marginBottom: 12 }}>Registered domains</h3>
        {!data?.data?.length && <p className="help">No domains yet.</p>}
        {data?.data?.map((d: any) => (
          <div key={d.id} style={{ borderTop: "1px solid var(--border)", padding: "14px 0" }}>
            <div className="row">
              <strong>{d.name}</strong>
              <span className={`badge ${d.status === "verified" ? "ok" : d.status === "failed" ? "bad" : "warn"}`}>
                {d.status}
              </span>
              <span className="badge">{d.stream}</span>
              <span style={{ flex: 1 }} />
              <button onClick={() => setOpen(open === d.id ? null : d.id)}>DNS</button>
              <button className="good" onClick={() => verify(d.id)}>Verify DNS</button>
              <button className="danger" onClick={() => remove(d.id)}>Remove</button>
            </div>
            <div className="help" style={{ marginTop: 6 }}>
              SPF {d.spf_ok ? "✓" : "✗"} · DKIM {d.dkim_ok ? "✓" : "✗"} · DMARC {d.dmarc_ok ? "✓" : "✗"}
            </div>
            {open === d.id && (
              <table style={{ marginTop: 10 }}>
                <thead>
                  <tr><th>Record</th><th>Name</th><th>Value</th></tr>
                </thead>
                <tbody>
                  {d.records?.map((r: any, i: number) => (
                    <tr key={i}>
                      <td>{r.record}<div className="mono" style={{ color: "var(--muted)" }}>{r.type}</div></td>
                      <td className="mono">{r.name}</td>
                      <td><div className="val mono">{r.value}</div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        ))}
      </div>
    </Shell>
  );
}
