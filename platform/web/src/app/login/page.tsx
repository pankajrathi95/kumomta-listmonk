"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import Link from "next/link";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("admin@example.com");
  const [password, setPassword] = useState("ChangeMeNow!123");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setErr("");
    try {
      const data = await api<any>("/v1/auth/login", {
        method: "POST",
        auth: "none",
        body: JSON.stringify({ email, password }),
      });
      localStorage.setItem("token", data.access_token);
      if (data.org?.id) localStorage.setItem("orgId", data.org.id);
      localStorage.setItem("user", JSON.stringify(data.user));
      router.push("/dashboard");
    } catch (e: any) {
      setErr(e.message || "Login failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-wrap">
      <form className="card auth-card" onSubmit={onSubmit}>
        <h1>Sign in</h1>
        <p className="sub">Agency multi-domain email platform</p>
        <label>Email</label>
        <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" required />
        <div style={{ height: 12 }} />
        <label>Password</label>
        <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" required />
        {err && <p style={{ color: "var(--bad)" }}>{err}</p>}
        <div className="row" style={{ marginTop: 16 }}>
          <button className="primary" disabled={loading} type="submit">
            {loading ? "…" : "Sign in"}
          </button>
          <Link href="/register" style={{ marginLeft: "auto" }}>
            Create agency
          </Link>
        </div>
      </form>
    </div>
  );
}
