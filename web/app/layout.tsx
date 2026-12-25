import type { Metadata } from "next";
import { Suspense } from "react";

import { SiteHeader } from "@/components/SiteHeader";

import "./globals.css";

export const metadata: Metadata = {
  title: "Ambient email agent",
  description: "A LangGraph email assistant with human-in-the-loop approvals and long-term memory.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full flex-col bg-zinc-50 text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2">
          Skip to content
        </a>
        <Suspense fallback={<div className="h-[3.25rem] border-b border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900" />}>
          <SiteHeader />
        </Suspense>
        <main id="main" className="mx-auto w-full min-w-0 max-w-6xl flex-1 px-4 py-8">
          {children}
        </main>
        <footer className="border-t border-zinc-200 py-4 text-center text-xs text-zinc-500 dark:border-zinc-800">
          All emails and people in this demo are fictitious.
        </footer>
      </body>
    </html>
  );
}
