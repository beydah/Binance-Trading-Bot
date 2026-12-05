"use client";

import * as React from "react";
import {
  Activity,
  BookOpen,
  CandlestickChart,
  LayoutDashboard,
  ShieldAlert,
  TrendingUp,
  X,
} from "lucide-react";
import { Separator } from "@/components/ui/separator";
import type { DashboardTab, DataSourceMode } from "@/lib/types";
import { cn } from "@/lib/utils";

export interface NavItem {
  id: DashboardTab;
  label: string;
  shortLabel: string;
  testId: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const SIDEBAR_NAV_ITEMS: NavItem[] = [
  {
    id: "overview",
    label: "Overview & Signals",
    shortLabel: "Overview",
    testId: "nav-overview",
    icon: LayoutDashboard,
  },
  {
    id: "optimizer",
    label: "Walk-Forward Lab",
    shortLabel: "Walk-Forward",
    testId: "nav-optimizer",
    icon: TrendingUp,
  },
  {
    id: "ledger",
    label: "Execution & Ledger",
    shortLabel: "Ledger",
    testId: "nav-ledger",
    icon: BookOpen,
  },
  {
    id: "risk",
    label: "Risk & Exchanges",
    shortLabel: "Risk",
    testId: "nav-risk",
    icon: ShieldAlert,
  },
];

interface AppSidebarProps {
  activeTab: DashboardTab;
  onSelectTab: (tab: DashboardTab) => void;
  collapsed: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  mode: DataSourceMode;
  circuitBreakerTripped: boolean;
}

export function AppSidebar({
  activeTab,
  onSelectTab,
  collapsed,
  mobileOpen,
  onCloseMobile,
  mode,
  circuitBreakerTripped,
}: AppSidebarProps) {
  const sidebarBody = (isMobileDrawer: boolean) => {
    const isCompact = !isMobileDrawer && collapsed;
    return (
      <div className="flex h-full flex-col bg-card text-card-foreground">
        {/* Workspace Header */}
        <div
          className={cn(
            "flex h-12 shrink-0 items-center border-b border-border px-3",
            isCompact ? "justify-center" : "justify-between"
          )}
        >
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <CandlestickChart className="h-4 w-4" aria-hidden="true" />
            </div>
            {!isCompact && (
              <span className="truncate text-xs font-semibold tracking-tight text-foreground">
                Binance Bot · Spot v2.4
              </span>
            )}
          </div>
          {isMobileDrawer && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation"
              className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-accent-foreground cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>

        {/* Grouped Navigation */}
        <nav
          aria-label="Control plane navigation"
          className="flex-1 space-y-4 overflow-y-auto px-2 py-3"
        >
          <div className="space-y-1">
            {!isCompact && (
              <p className="px-2 pb-1 text-[11px] font-medium text-muted-foreground">
                Control Plane
              </p>
            )}
            <ul className="space-y-1">
              {SIDEBAR_NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      data-testid={isMobileDrawer ? undefined : item.testId}
                      aria-current={isActive ? "page" : undefined}
                      title={isCompact ? item.label : undefined}
                      onClick={() => {
                        onSelectTab(item.id);
                        if (isMobileDrawer) onCloseMobile();
                      }}
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition-colors duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        isCompact && "justify-center px-0",
                        isActive
                          ? "bg-accent text-accent-foreground"
                          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
                      )}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {!isCompact && (
                        <span className="truncate">{item.label}</span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>

        <Separator />

        {/* Bottom Telemetry Status */}
        <div
          className={cn(
            "shrink-0 px-2.5 py-3",
            isCompact ? "flex justify-center" : "space-y-1.5"
          )}
        >
          <div
            className="flex items-center gap-1.5 text-[11px] tracking-tight text-muted-foreground"
            title="Prometheus /metrics · OTel Active"
          >
            <span
              className={cn(
                "h-2 w-2 shrink-0 rounded-full",
                circuitBreakerTripped ? "bg-rose-500" : "bg-emerald-500"
              )}
              aria-hidden="true"
            />
            {!isCompact && (
              <span className="font-mono-num whitespace-nowrap">
                Prometheus /metrics · OTel Active
              </span>
            )}
          </div>
          {!isCompact && (
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <Activity className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span className="truncate">
                {mode === "live" ? "FastAPI Live Control Plane" : "Keyless Snapshot Mode"}
              </span>
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <>
      {/* Desktop collapsible rail */}
      <aside
        aria-label="Primary sidebar"
        className={cn(
          "hidden md:flex shrink-0 flex-col border-r border-border transition-[width] duration-200 ease-out",
          collapsed ? "w-14" : "w-60"
        )}
      >
        <div className="sticky top-0 h-screen">{sidebarBody(false)}</div>
      </aside>

      {/* Mobile overlay drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-60 border-r border-border">
            {sidebarBody(true)}
          </aside>
        </div>
      )}
    </>
  );
}
