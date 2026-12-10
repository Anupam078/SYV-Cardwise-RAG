import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CardWise",
  description: "A sample credit card recommendation demo."
};

export default function RootLayout({
  children
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
