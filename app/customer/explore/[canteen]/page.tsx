import { CanteenStore } from "@/components/food/CanteenStore";

export default async function CustomerCanteenPage({ params }: { params: Promise<{ canteen: string }> }) {
  const { canteen } = await params;
  return <CanteenStore vendorId={decodeURIComponent(canteen)} itemHrefBase="/customer/food" exploreHref="/customer/explore" />;
}
