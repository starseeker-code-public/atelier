/** Money is integer minor units everywhere (invariant: never floats in state).
 * Formatting is the only place division happens. */
export function formatMoney(minor: number, currency: string): string {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
  }).format(minor / 100);
}
