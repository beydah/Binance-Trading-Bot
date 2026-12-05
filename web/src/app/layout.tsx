import type { Metadata } from "next";
import { JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-plus-jakarta",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Quant Desk — Binance Spot Algorithmic Trading Control Plane",
  description:
    "Institutional spot trading showcase with Golden-Five multi-timeframe signals, walk-forward backtest optimizer, SQLAlchemy PnL ledger, OCO trailing protection, and drawdown circuit breaker.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${plusJakarta.variable} ${jetbrainsMono.variable} dark`}>
      <body className="min-h-screen bg-[#090d16] text-[#f1f5f9] antialiased selection:bg-[#38bdf8]/30 selection:text-[#f1f5f9]">
        {children}
      </body>
    </html>
  );
}
