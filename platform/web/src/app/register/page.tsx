"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import Link from "next/link";

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({ email: "", password: "", name: "", org_name: "" });
  const [bootstrapKey, setBootstrapKey] = useState("");
  const [err, setErr] = useState("");

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      const data = await api<any>("/v1/auth/register", {
        method: "POST",
        auth: "none",
        body: JSON.stringify(form),
      });
      localStorage.setItem("token", data.access_token);
      localStorage.setItem("orgId", data.org.id);
      localStorage.setItem("user", JSON.stringify(data.user));
      if (data.bootstrap_api_key) setBootstrapKey(data.bootstrap_api_key);
      else router.push("/dashboard");
    } catch (e: any) {
      setErr(e.message);
    }
  }

  if (bootstrapKey) {
    return (
      <div className="auth-wrap">
        <div className="card auth-card">
          <h1>Agency created</h1>
          <p className="sub">Copy your first API key now — it will not be shown again.</p>
          <div className="val mono">{bootstrapKey}</div>
          <button className="primary" style={{ marginTop: 16 }} onClick={() => router.push("/dashboard")}>
            Continue to dashboard
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-wrap">
      <form className="card auth-card" onSubmit={onSubmit}>
        <h1>Create agency</h1>
        <p className="sub">One box for your multi-brand sending workspace</p>
        {(["org_name", "name", "email", "password"] as const).map((k) => (
          <div key={k} style={{ marginBottom: 12 }}>
            <label>{k.replace("_", " ")}</label>
            <input
              type={k === "password" ? "password" : k === "email" ? "email" : "text"}
              required
              value={(form as any)[k]}
              onChange={(e) => setForm({ ...form, [k]: e.target.value })}
            />
          </div>
        ))}
        {err && <p style={{ color: "var(--bad)" }}>{err}</p>}
        <div className="row">
          <button className="primary" type="submit">Create</button>
          <Link href="/login" style={{ marginLeft: "auto" }}>Sign in</Link>
        </div>
      </form>
    </div>
  );
}
