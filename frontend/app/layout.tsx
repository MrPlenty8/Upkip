import type { Metadata } from "next";
import { Archivo } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

const archivo = Archivo({ subsets: ["latin"], axes: ["wdth"], variable: "--font", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Upkeep: sourcing and delivery for businesses", template: "%s | Upkeep" },
  description: "Tell us what your business needs. We quote it, buy it, pack it and deliver it.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" className={archivo.variable}><body>{children}</body></html>;
}
