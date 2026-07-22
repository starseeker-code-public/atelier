import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";
import { cn } from "./cn";

const badgeVariants = cva(
  "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
  {
    variants: {
      tone: {
        neutral: "bg-brand/10 text-ink",
        success: "bg-emerald-100 text-emerald-900",
        warning: "bg-amber-100 text-amber-900",
        danger: "bg-red-100 text-red-900",
        info: "bg-sky-100 text-sky-900",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

/** Order-state → tone, shared by storefront and dashboard. */
export const ORDER_STATE_TONES: Record<string, VariantProps<typeof badgeVariants>["tone"]> = {
  pending: "neutral",
  paying: "info",
  paid: "success",
  fulfilling: "info",
  shipped: "success",
  refunded: "warning",
  cancelled: "danger",
};

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
