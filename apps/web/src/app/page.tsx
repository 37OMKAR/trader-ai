"use client";

import React, { useEffect, useState } from "react";
import { MarketProvider } from "@/lib/market";
import { PageId, Sidebar, TopBar } from "@/components/Shell";
import FundView from "@/views/Fund";
import FloorView from "@/views/Floor";
import BoardroomView from "@/views/Boardroom";
import CompanyView from "@/views/Company";
import LiveMarketView from "@/views/LiveMarket";
import FuturesView from "@/views/Futures";
import CommoditiesView from "@/views/Commodities";
import ReportsView from "@/views/Reports";
import JournalView from "@/views/Journal";
import DayTradingView from "@/views/DayTrading";
import ScannerView from "@/views/Scanner";
import MarketsView from "@/views/Markets";
import SignalsView from "@/views/Signals";
import OptionsView from "@/views/Options";
import HermesView from "@/views/Hermes";
import CommitteeView from "@/views/Committee";
import MultibaggerView from "@/views/Multibagger";
import AuditView from "@/views/Audit";
import ResearchView from "@/views/Research";
import StrategyView from "@/views/Strategy";
import PortfolioView from "@/views/Portfolio";
import SettingsView from "@/views/Settings";

const PAGES: Record<PageId, React.ComponentType> = {
  boardroom: BoardroomView, company: CompanyView, live: LiveMarketView, futures: FuturesView, commodities: CommoditiesView, reports: ReportsView, floor: FloorView, journal: JournalView, fund: FundView, daytrading: DayTradingView, scanner: ScannerView, markets: MarketsView, signals: SignalsView, options: OptionsView, hermes: HermesView,
  committee: CommitteeView, multibagger: MultibaggerView, audit: AuditView, research: ResearchView,
  strategy: StrategyView, portfolio: PortfolioView, settings: SettingsView,
};

export default function Home() {
  const [page, setPageState] = useState<PageId>("boardroom");
  // Pages stay mounted once opened, so a running chat, committee or scan, filters and loaded data
  // survive switching tabs. Hidden pages are not removed, only hidden.
  const [opened, setOpened] = useState<PageId[]>(["boardroom"]);
  const open = (p: PageId) => { setPageState(p); setOpened((o) => (o.includes(p) ? o : [...o, p])); };
  useEffect(() => {
    const h = window.location.hash.slice(1) as PageId;
    if (h && h in PAGES) open(h);
  }, []);
  const setPage = (p: PageId) => { open(p); history.replaceState(null, "", `#${p}`); document.getElementById("main-scroll")?.scrollTo(0, 0); };
  return (
    <MarketProvider>
      <div className="flex h-screen overflow-hidden">
        <Sidebar page={page} setPage={setPage} />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <main id="main-scroll" className="flex-1 overflow-y-auto px-6 py-6">
            {opened.map((p) => {
              const View = PAGES[p];
              return <div key={p} hidden={p !== page} className="mx-auto max-w-[1360px]"><View /></div>;
            })}
          </main>
        </div>
      </div>
    </MarketProvider>
  );
}
