import type { MetadataRoute } from "next";

export const dynamic = "force-static"; // also works as a plain file in the static export

// Lets phones install the app ("Add to Home screen"): own icon, full screen, no browser bar.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Little Agent Lab",
    short_name: "Agent Lab",
    description: "A private AI assistant for chat, documents and spreadsheets, running on your own computer.",
    id: "/",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#f7f8f4",
    theme_color: "#183e37",
    categories: ["productivity", "utilities"],
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
