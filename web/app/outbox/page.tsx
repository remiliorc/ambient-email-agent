import type { Metadata } from "next";

import { OutboxView } from "./OutboxView";

export const metadata: Metadata = { title: "Outbox · Ambient email agent" };

export default function OutboxPage() {
  return <OutboxView />;
}
