import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "PaLaro — NBA Predictions",
    short_name: "PaLaro",
    description:
      "NBA game predictions, player props, and a correlated parlay lab.",
    start_url: "/dashboard",
    scope: "/",
    display: "standalone",
    background_color: "#0b1b3a",
    theme_color: "#0b1b3a",
    icons: [
      {
        src: "/pwa-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/pwa-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/pwa-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
