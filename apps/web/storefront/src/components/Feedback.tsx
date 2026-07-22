import { Spinner } from "@atelier/ui";
import { friendlyMessage } from "../lib/api";

export function PageSpinner() {
  return (
    <div className="flex justify-center py-16">
      <Spinner className="size-8" />
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  return (
    <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">
      {friendlyMessage(error)}
    </p>
  );
}
