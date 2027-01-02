import type { Metadata, Viewport } from "next";
import { connection } from "next/server";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Datiemo", template: "%s | Datiemo" },
  description: "Invitations, replies and seats for your event, in one place.",
  // Telephone numbers and dates on a page should not turn into links by themselves.
  formatDetection: { telephone: false, date: false, address: false, email: false },
};

export const viewport: Viewport = {
  colorScheme: "light dark",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f3f7" },
    { media: "(prefers-color-scheme: dark)", color: "#17121b" },
  ],
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Makes every page when it is asked for. The security headers and run-time settings need this.
  await connection();
  return (
    <html lang="en">
      <body className="min-h-dvh bg-page font-sans text-ink antialiased">{children}</body>
    </html>
  );
}
