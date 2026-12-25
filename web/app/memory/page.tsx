import type { Metadata } from "next";

import { MemoryView } from "./MemoryView";

export const metadata: Metadata = { title: "Memory · Ambient email agent" };

export default function MemoryPage() {
  return <MemoryView />;
}
