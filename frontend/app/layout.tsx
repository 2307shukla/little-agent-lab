import type { Metadata, Viewport } from "next";
import "./globals.css";
import RegisterServiceWorker from "./RegisterServiceWorker";

export const metadata: Metadata = {
  title: "Little Agent Lab",
  description: "A private AI assistant for chat, documents and spreadsheets, running on your own computer.",
  applicationName: "Little Agent Lab",
  appleWebApp: { capable: true, title: "Agent Lab", statusBarStyle: "default" },
  icons: {
    icon: [{ url: "/favicon.png", type: "image/png" }, { url: "/icon-192.png", sizes: "192x192", type: "image/png" }],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180" }],
  },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",  // full screen on phones with notches; padding uses safe-area insets
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f7f8f4" },
    { media: "(prefers-color-scheme: dark)", color: "#111815" },
  ],
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}<RegisterServiceWorker /></body></html>;
}
