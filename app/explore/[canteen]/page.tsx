import { CanteenStore } from "@/components/food/CanteenStore";
import { MarketingShell } from "@/components/layout/MarketingShell";

export default async function CanteenPage({ params }: { params: Promise<{ canteen: string }> }) {
  const { canteen } = await params;
  return (
    <MarketingShell>
      <div className="mx-auto max-w-6xl px-4 py-8">
        <CanteenStore vendorId={decodeURIComponent(canteen)} itemHrefBase="/food" exploreHref="/explore" />
      </div>
    </MarketingShell>
  );
}
