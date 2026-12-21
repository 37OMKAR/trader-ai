import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Trader Pro — AI research desk for India and US markets",
  description: "LongCat 2.5 agent firm: live markets, committee decisions, multibagger research, autonomous paper fund and an independent audit.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
