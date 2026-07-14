import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kumo Agency",
  description: "Agency multi-domain email platform",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
