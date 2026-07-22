import { cn } from "./cn";

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      role="status"
      aria-label="loading"
      className={cn(
        "inline-block size-5 animate-spin rounded-full border-2 border-brand/30 border-t-brand",
        className,
      )}
    />
  );
}
