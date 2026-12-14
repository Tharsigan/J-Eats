"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { ReceiptPanel } from "@/components/receipt/ReceiptView";
import { Card } from "@/components/ui/Card";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

function ReceiptPage() {
  const id = useSearchParams().get("id");
  return (
    <div className="space-y-6">
      <PageIntro crumb="Customer / My Orders / Receipt" title="Your receipt" subtitle={id ? `Order ${id}` : undefined} />
      <ReceiptPanel orderId={id} />
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<Card className="text-sm text-muted">Loading receipt…</Card>}>
      <ReceiptPage />
    </Suspense>
  );
}
