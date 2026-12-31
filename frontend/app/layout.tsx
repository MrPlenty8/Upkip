import type { Metadata } from "next";
import { Nunito } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

const nunito = Nunito({ subsets: ["latin"], variable: "--font", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Upkip: sourcing and delivery for businesses", template: "%s | Upkip" },
  description: "Tell us what your business needs. We quote it, buy it, pack it and deliver it.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" className={nunito.variable}><body>{children}</body></html>;
}
