import { Input as UiInput } from "@atelier/ui";
import type { ComponentProps, ReactElement, Ref } from "react";

/**
 * `@atelier/ui`'s Input spreads every prop onto the underlying `<input>`, and
 * React 19 passes `ref` through as a regular prop — but the package's prop
 * type does not declare `ref`, which react-hook-form's `register()` needs.
 * This re-typed alias (same runtime component) makes the ref visible to TS.
 */
export const RefInput = UiInput as (
  props: ComponentProps<typeof UiInput> & { ref?: Ref<HTMLInputElement> },
) => ReactElement;
