import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "BicoX Studio | Create original music",
  description:
    "A music creation studio built for original songs and African musical expression.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
