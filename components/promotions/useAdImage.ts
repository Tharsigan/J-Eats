"use client";

import { adImageSrc, type ExploreAd } from "@/lib/api/promotions";
import { useEffect, useState } from "react";

/** Loads an ad's picture, with the signed-in token when it isn't public yet. */
export function useAdImage(ad: Pick<ExploreAd, "imageUrl" | "status">) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    let alive = true;
    adImageSrc(ad).then((u) => {
      url = u;
      if (alive) setSrc(u);
    }).catch(() => alive && setSrc(""));
    return () => {
      alive = false;
      if (url.startsWith("blob:")) URL.revokeObjectURL(url);
    };
  }, [ad.imageUrl, ad.status]); // eslint-disable-line react-hooks/exhaustive-deps
  return src;
}
