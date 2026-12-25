import type { Metadata } from "next";

import { InboxView } from "./InboxView";

export const metadata: Metadata = { title: "Inbox · Ambient email agent" };

export default function InboxPage() {
  return <InboxView />;
}
