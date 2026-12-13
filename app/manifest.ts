import type { MetadataRoute } from "next";

/** Lets J Eats be added to a phone's home screen (needed for alerts on iPhone, iOS 16.4+). */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "J Eats — Campus cafeteria & peer delivery",
    short_name: "J Eats",
    description: "Order from campus canteens at the University of Sri Jayewardenepura and track it to your door.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#17873a",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
