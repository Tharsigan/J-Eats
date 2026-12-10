"use client";

import { PendingApprovals } from "@/components/admin/PendingApprovals";
import { PageIntro } from "@/components/layout/PageIntro";
import { Card } from "@/components/ui/Card";
import { Suspense } from "react";

export default function AdminApprovalsPage() {
  return (
    <div>
      <PageIntro
        crumb="Admin / Pending Approvals"
        title="Review account applications."
        subtitle="Check documents and approve customer, rider and cafeteria accounts. Use the buttons to jump to a role, customer type or faculty."
      />
      {/* Filters and Review links live in the URL (?status=&role=&group=&faculty=&focus=). */}
      <Suspense
        fallback={
          <Card>
            <p className="text-sm text-muted">Loading applications…</p>
          </Card>
        }
      >
        <PendingApprovals />
      </Suspense>
    </div>
  );
}
