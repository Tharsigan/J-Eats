"use client";

import { PromoCodes } from "@/components/finance/PromoCodes";
import { PageIntro } from "@/components/layout/PageIntro";
import { Card } from "@/components/ui/Card";
import { isLive } from "@/lib/api/client";

/** A cafeteria's own promo codes (11 Dec 2026): it creates them and pays for the discounts. */
export default function CafeteriaPromosPage() {
  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Cafeteria / Promos"
        title="Your discounts, your call."
        subtitle="Create codes for your food. The discount comes out of your earnings; J Eats doesn't add or take anything."
      />
      {isLive("cafeteria") ? (
        <PromoCodes scope="cafeteria" />
      ) : (
        <Card className="text-sm text-muted">Promo codes need the J Eats API (the browser demo has no ledger).</Card>
      )}
    </div>
  );
}
