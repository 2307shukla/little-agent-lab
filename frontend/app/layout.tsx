import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Little Agent Lab",
  description: "A local AI document workflow playground",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
