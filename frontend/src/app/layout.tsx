import type { Metadata } from "next";
import { Geist, Geist_Mono, Roboto, Roboto_Serif } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-geist-sans",
});

const geistMono = Geist_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-geist-mono",
});

const roboto = Roboto({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-roboto",
});

const robotoSerif = Roboto_Serif({
  subsets: ["latin"],
  style: ["italic"],
  weight: ["400", "500"],
  variable: "--font-roboto-serif",
});

export const metadata: Metadata = {
  title: "Argus — Graph-Augmented Agreement Review",
  description:
    "Contracts hide their answers in defined terms. Argus walks clause, definition, and cross-reference graphs in HydraDB before answering.",
  icons: {
    icon: [
      { url: "/argus-logo/favicon.ico", sizes: "any" },
      { url: "/argus-logo/favicon.svg", type: "image/svg+xml" },
      { url: "/argus-logo/favicon-32.png", sizes: "32x32", type: "image/png" },
      { url: "/argus-logo/favicon-16.png", sizes: "16x16", type: "image/png" },
    ],
    apple: [
      { url: "/argus-logo/apple-touch-icon.png", sizes: "180x180", type: "image/png" },
    ],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} ${roboto.variable} ${robotoSerif.variable}`}
    >
      <body>{children}</body>
    </html>
  );
}
