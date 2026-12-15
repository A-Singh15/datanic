import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Datanic · Operations Copilot",
  description: "A governed reliability copilot for telemetry, incidents, and runbooks.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
