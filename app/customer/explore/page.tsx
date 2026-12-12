import { ExploreFood } from "@/components/food/ExploreFood";

export default async function CustomerExplorePage({ searchParams }: { searchParams: Promise<{ q?: string; cat?: string; canteen?: string }> }) {
  const { q, cat, canteen } = await searchParams;
  return <ExploreFood itemHrefBase="/customer/food" initialQuery={q ?? ""} initialCategory={cat ?? "All food"} initialCanteen={canteen ?? ""} exploreHref="/customer/explore" />;
}
