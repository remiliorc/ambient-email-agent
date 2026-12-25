import type { Metadata } from "next";

import { EvalsView } from "./EvalsView";

export const metadata: Metadata = { title: "Evals · Ambient email agent" };

export default function EvalsPage() {
  return <EvalsView />;
}
