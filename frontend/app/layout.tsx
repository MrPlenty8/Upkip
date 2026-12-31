import type { Metadata } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";
import "./globals.css";

// Stack Sans Text (SIL Open Font License), served by the app itself: this Next.js release does not list it.
const stackSans = localFont({ src: "./fonts/stack-sans-text.woff2", variable: "--font", weight: "200 700", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Upkip: sourcing and delivery for businesses", template: "%s | Upkip" },
  description: "Tell us what your business needs. We quote it, buy it, pack it and deliver it.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" className={stackSans.variable}><body>{children}</body></html>;
}
