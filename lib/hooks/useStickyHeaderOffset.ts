"use client";

import { useEffect } from "react";

/**
 * Publishes the sticky site header's height as the CSS variable --explore-top on <html>,
 * so Explore Food's scrolling panel and the canteen page's category bar sit right below
 * it in every shell (public, customer).
 */
export function useStickyHeaderOffset() {
  useEffect(() => {
    const header = document.querySelector<HTMLElement>("header.sticky");
    if (!header) return;
    const root = document.documentElement;
    const sync = () => root.style.setProperty("--explore-top", `${header.offsetHeight}px`);
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(header);
    return () => {
      ro.disconnect();
      root.style.removeProperty("--explore-top");
    };
  }, []);
}
