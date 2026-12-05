import { Minus, TrendingDown, TrendingUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { RiskLevel, SignalAction } from "@/lib/types";

export function SignalBadge({ signal }: { signal: SignalAction }) {
  if (signal === "BUY") {
    return (
      <Badge variant="success">
        <TrendingUp className="h-3 w-3" aria-hidden="true" />
        <span>BUY</span>
      </Badge>
    );
  }
  if (signal === "SELL") {
    return (
      <Badge variant="destructive">
        <TrendingDown className="h-3 w-3" aria-hidden="true" />
        <span>SELL</span>
      </Badge>
    );
  }
  return (
    <Badge variant="warning">
      <Minus className="h-3 w-3" aria-hidden="true" />
      <span>HOLD</span>
    </Badge>
  );
}

export function RiskLevelBadge({ level }: { level: RiskLevel }) {
  const variantMap: Record<
    RiskLevel,
    "success" | "outline" | "warning" | "destructive"
  > = {
    LOW: "success",
    MEDIUM: "outline",
    HIGH: "warning",
    EXTREME: "destructive",
  };
  return <Badge variant={variantMap[level]}>{level} RISK</Badge>;
}
