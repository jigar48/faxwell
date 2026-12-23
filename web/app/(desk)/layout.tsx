"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { api, message, type User } from "@/lib/api";
import { UserContext } from "@/lib/user";

export default function DeskLayout({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");
  const path = usePathname();

  useEffect(() => {
    api<User>("/me").then(setUser, (e) => setError(message(e)));
  }, []);

  if (!user) return error ? <p className="notice error page">{error}</p> : null;
  const link = (href: string, label: string) => (
    <Link href={href} aria-current={(href === "/" ? path === "/" || path.startsWith("/documents") : path === href) ? "page" : undefined}>
      {label}
    </Link>
  );
  return (
    <UserContext value={user}>
      <header className="top">
        <Link href="/" className="brand">Faxwell</Link>
        <nav>
          {link("/", "Documents")}
          {link("/insights", "Insights")}
          {user.role === "admin" && link("/audit", "Audit log")}
        </nav>
        {user.demo && <span className="demo">{user.extractor === "rules" ? "Demo, AI off" : "Demo"}</span>}
        <span className="who">{user.name}</span>
        <button onClick={() => api("/logout", "POST").finally(() => window.location.assign("/login"))}>Sign out</button>
      </header>
      {children}
    </UserContext>
  );
}
