import type { Metadata } from "next";
import { Suspense } from "react";

import { ThreadView } from "./ThreadView";

export const metadata: Metadata = { title: "Agent run · Ambient email agent" };

export default function ThreadPage() {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">Loading run…</p>}>
      <ThreadView />
    </Suspense>
  );
}
