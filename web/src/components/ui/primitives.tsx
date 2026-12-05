"use client";

import * as React from "react";
import * as SelectPrimitive from "@radix-ui/react-select";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { Slot } from "@radix-ui/react-slot";
import {
  Check,
  ChevronDown,
  Minus,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { RiskLevel, SignalAction } from "@/lib/types";

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  asChild?: boolean;
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { className, variant = "secondary", size = "md", asChild = false, ...props },
    ref
  ) => {
    const Comp = asChild ? Slot : "button";
    const variantClasses: Record<NonNullable<ButtonProps["variant"]>, string> = {
      primary:
        "bg-[#38bdf8] text-[#090d16] hover:bg-[#7dd3fc] border border-[#38bdf8] font-semibold",
      secondary:
        "bg-[#151f33] text-[#f1f5f9] hover:bg-[#1e293b] border border-[#334155] font-medium",
      ghost:
        "bg-transparent text-[#cbd5e1] hover:bg-[#151f33] hover:text-[#f1f5f9] border border-transparent font-medium",
      danger:
        "bg-[#fb7185]/15 text-[#fda4af] hover:bg-[#fb7185]/25 border border-[#fb7185]/50 font-semibold",
    };

    const sizeClasses: Record<NonNullable<ButtonProps["size"]>, string> = {
      sm: "h-8 px-3 text-xs rounded-md",
      md: "h-9 px-4 text-sm rounded-lg",
    };

    return (
      <Comp
        ref={ref}
        className={cn(
          "inline-flex items-center justify-center gap-2 whitespace-nowrap transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-2 focus-visible:outline-[#38bdf8] focus-visible:outline-offset-2",
          variantClasses[variant],
          sizeClasses[size],
          className
        )}
        {...props}
      />
    );
  }
);
Button.displayName = "Button";

export interface SelectOption {
  value: string;
  label: string;
}

export function QuantSelect({
  value,
  onValueChange,
  options,
  ariaLabel,
  className,
}: {
  value: string;
  onValueChange: (val: string) => void;
  options: SelectOption[];
  ariaLabel: string;
  className?: string;
}) {
  return (
    <SelectPrimitive.Root value={value} onValueChange={onValueChange}>
      <SelectPrimitive.Trigger
        aria-label={ariaLabel}
        className={cn(
          "inline-flex h-9 items-center justify-between gap-2 rounded-lg border border-[#334155] bg-[#0c121f] px-3 text-sm text-[#f1f5f9] hover:border-[#475569] focus-visible:outline-2 focus-visible:outline-[#38bdf8] focus-visible:outline-offset-2 cursor-pointer",
          className
        )}
      >
        <SelectPrimitive.Value />
        <SelectPrimitive.Icon className="text-[#94a3b8]">
          <ChevronDown className="h-4 w-4" aria-hidden="true" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          sideOffset={4}
          className="z-50 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-lg border border-[#334155] bg-[#101726] p-1 text-[#f1f5f9] shadow-xl"
        >
          <SelectPrimitive.Viewport>
            {options.map((opt) => (
              <SelectPrimitive.Item
                key={opt.value}
                value={opt.value}
                className="relative flex cursor-pointer select-none items-center justify-between gap-3 rounded-md px-2.5 py-2 text-sm text-[#cbd5e1] outline-none data-[highlighted]:bg-[#1e293b] data-[highlighted]:text-[#f1f5f9]"
              >
                <SelectPrimitive.ItemText>{opt.label}</SelectPrimitive.ItemText>
                <SelectPrimitive.ItemIndicator>
                  <Check className="h-3.5 w-3.5 text-[#38bdf8]" aria-hidden="true" />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}

export function QuantSwitch({
  checked,
  onCheckedChange,
  id,
  ariaLabel,
  dangerWhenChecked = false,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  id?: string;
  ariaLabel: string;
  dangerWhenChecked?: boolean;
}) {
  return (
    <SwitchPrimitive.Root
      id={id}
      checked={checked}
      onCheckedChange={onCheckedChange}
      aria-label={ariaLabel}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:outline-2 focus-visible:outline-[#38bdf8] focus-visible:outline-offset-2",
        checked
          ? dangerWhenChecked
            ? "border-[#fb7185] bg-[#fb7185]/35"
            : "border-[#34d399] bg-[#34d399]/35"
          : "border-[#475569] bg-[#0c121f]"
      )}
    >
      <SwitchPrimitive.Thumb
        className={cn(
          "pointer-events-none block h-4 w-4 rounded-full transition-transform",
          checked
            ? dangerWhenChecked
              ? "translate-x-5.5 bg-[#fda4af]"
              : "translate-x-5.5 bg-[#34d399]"
            : "translate-x-1 bg-[#cbd5e1]"
        )}
      />
    </SwitchPrimitive.Root>
  );
}

export function QuantTooltip({
  content,
  children,
}: {
  content: string;
  children: React.ReactNode;
}) {
  return (
    <TooltipPrimitive.Provider delayDuration={150}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="z-50 max-w-xs rounded-md border border-[#334155] bg-[#151f33] px-3 py-2 text-xs text-[#f1f5f9] shadow-lg"
          >
            {content}
            <TooltipPrimitive.Arrow className="fill-[#334155]" />
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}

export function SignalBadge({ signal }: { signal: SignalAction }) {
  if (signal === "BUY") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#34d399]/40 bg-[#34d399]/10 px-2.5 py-0.5 text-xs font-semibold text-[#6ee7b7]">
        <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
        <span>BUY</span>
      </span>
    );
  }
  if (signal === "SELL") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#fb7185]/40 bg-[#fb7185]/10 px-2.5 py-0.5 text-xs font-semibold text-[#fda4af]">
        <TrendingDown className="h-3.5 w-3.5" aria-hidden="true" />
        <span>SELL</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[#fbbf24]/40 bg-[#fbbf24]/10 px-2.5 py-0.5 text-xs font-semibold text-[#fcd34d]">
      <Minus className="h-3.5 w-3.5" aria-hidden="true" />
      <span>HOLD</span>
    </span>
  );
}

export function RiskLevelBadge({ level }: { level: RiskLevel }) {
  const styles: Record<RiskLevel, string> = {
    LOW: "border-[#34d399]/40 bg-[#34d399]/10 text-[#6ee7b7]",
    MEDIUM: "border-[#38bdf8]/40 bg-[#38bdf8]/10 text-[#7dd3fc]",
    HIGH: "border-[#fbbf24]/40 bg-[#fbbf24]/10 text-[#fcd34d]",
    EXTREME: "border-[#fb7185]/40 bg-[#fb7185]/10 text-[#fda4af]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold",
        styles[level]
      )}
    >
      {level} RISK
    </span>
  );
}
