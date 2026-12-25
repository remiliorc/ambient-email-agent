"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

const LINKS = [
  { href: "/inbox", label: "Inbox" },
  { href: "/outbox", label: "Outbox" },
  { href: "/memory", label: "Memory" },
  { href: "/evals", label: "Evals" },
];

export function SiteHeader() {
  const pathname = usePathname();
  const [demo, setDemo] = useState<boolean | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    let active = true;
    fetch("/api/health", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: { demo_mode?: boolean }) => active && setDemo(Boolean(d.demo_mode)))
      .catch(() => active && setOffline(true));
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="border-b border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      {demo && (
        <div role="status" className="bg-amber-100 px-4 py-1.5 text-center text-sm font-medium text-amber-950 dark:bg-amber-900 dark:text-amber-50">
          Demo mode: scripted model responses. No real LLM is called and no email is sent.
        </div>
      )}
      {offline && (
        <div role="alert" className="bg-red-100 px-4 py-1.5 text-center text-sm font-medium text-red-900 dark:bg-red-950 dark:text-red-200">
          The agent backend is not reachable.
        </div>
      )}
      <nav aria-label="Main" className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <Link href="/inbox" className="mr-2 font-semibold tracking-tight">
          Ambient email agent
        </Link>
        <ul className="flex flex-wrap gap-1">
          {LINKS.map((l) => {
            const current = pathname === l.href || pathname.startsWith(`${l.href}/`);
            return (
              <li key={l.href}>
                <Link
                  href={l.href}
                  aria-current={current ? "page" : undefined}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-indigo-600 ${
                    current
                      ? "bg-indigo-50 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200"
                      : "text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                  }`}
                >
                  {l.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </header>
  );
}
