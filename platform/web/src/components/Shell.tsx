"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const links = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/domains", label: "Domains" },
  { href: "/messages", label: "Messages" },
  { href: "/api-keys", label: "API Keys" },
  { href: "/webhooks", label: "Webhooks" },
  { href: "/suppressions", label: "Suppressions" },
  { href: "/billing", label: "Billing" },
  { href: "/settings", label: "Settings" },
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const t = localStorage.getItem("token");
    if (!t) router.replace("/login");
    else setReady(true);
  }, [router]);

  if (!ready) return <div className="main">Loading…</div>;

  // Campaigns = listmonk, served by Caddy at /admin (not a Next.js route)
  const campaignsHref =
    process.env.NEXT_PUBLIC_LISTMONK_URL ||
    (typeof window !== "undefined" ? `${window.location.origin}/admin` : "/admin");

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">Kumo Agency</div>
        <nav className="nav">
          {links.map((l) => (
            <Link key={l.href} href={l.href} className={path.startsWith(l.href) ? "active" : ""}>
              {l.label}
            </Link>
          ))}
          <a href={campaignsHref} target="_blank" rel="noreferrer">
            Campaigns (listmonk) ↗
          </a>
          <a href="/docs" target="_blank" rel="noreferrer">
            API docs ↗
          </a>
        </nav>
        <div style={{ marginTop: 24 }}>
          <button
            className="ghost"
            onClick={() => {
              localStorage.clear();
              router.push("/login");
            }}
          >
            Log out
          </button>
        </div>
      </aside>
      <main className="main">{children}</main>
      <div id="toast" className="toast" />
    </div>
  );
}

export function toast(msg: string) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3500);
}
