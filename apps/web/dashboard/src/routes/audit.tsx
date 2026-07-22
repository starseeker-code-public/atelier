import type { AuditEntryOut } from "@atelier/api-types";
import { Button, Input, Label, Spinner, TBody, TD, TH, THead, TR, Table } from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

const LIMITS = ["25", "50", "100", "200"] as const;

function JsonCell({ value }: { value: Record<string, unknown> | null }) {
  if (value === null) return <span className="text-ink/40">—</span>;
  return (
    <code className="block max-w-56 overflow-x-auto whitespace-nowrap rounded bg-brand/5 px-1.5 py-0.5 text-xs">
      {JSON.stringify(value)}
    </code>
  );
}

export function AuditPage() {
  const [action, setAction] = useState("");
  const [limit, setLimit] = useState<string>("50");
  const [page, setPage] = useState(0);

  const entries = useQuery({
    queryKey: ["audit", action, limit, page],
    queryFn: () => {
      const params = new URLSearchParams();
      if (action.trim()) params.set("action", action.trim());
      params.set("limit", limit);
      params.set("offset", String(page * (Number(limit) || 50)));
      return api<AuditEntryOut[]>(`/dashboard/audit?${params.toString()}`);
    },
  });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-ink">Audit log</h1>

      <div className="flex flex-wrap items-end gap-3">
        <div>
          <Label htmlFor="audit-action">Action</Label>
          <Input
            id="audit-action"
            className="w-64"
            placeholder="e.g. product.update"
            value={action}
            onChange={(e) => setAction(e.target.value)}
          />
        </div>
        <div>
          <Label htmlFor="audit-limit">Limit</Label>
          <select
            id="audit-limit"
            className="h-10 rounded-md border border-brand/25 bg-white px-3 text-sm text-ink"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
          >
            {LIMITS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </div>
      </div>

      {entries.isPending ? <Spinner /> : null}
      {entries.error ? <p className="text-sm text-red-700">{entries.error.message}</p> : null}

      {entries.data ? (
        entries.data.length === 0 ? (
          <p className="text-sm text-ink/60">No audit entries match.</p>
        ) : (
          <Table>
            <THead>
              <TR>
                <TH>When</TH>
                <TH>Action</TH>
                <TH>Actor</TH>
                <TH>Target</TH>
                <TH>Before</TH>
                <TH>After</TH>
                <TH>IP</TH>
              </TR>
            </THead>
            <TBody>
              {entries.data.map((entry) => (
                <TR key={entry.id}>
                  <TD className="whitespace-nowrap text-xs text-ink/70">
                    {new Date(entry.created_at).toLocaleString()}
                  </TD>
                  <TD className="font-mono text-xs">{entry.action}</TD>
                  <TD className="font-mono text-xs">
                    {entry.actor_user_id ? entry.actor_user_id.slice(0, 8) : "—"}
                  </TD>
                  <TD className="text-xs">
                    {entry.target_type}
                    <span className="font-mono text-ink/50"> {entry.target_id.slice(0, 8)}</span>
                  </TD>
                  <TD>
                    <JsonCell value={entry.before} />
                  </TD>
                  <TD>
                    <JsonCell value={entry.after} />
                  </TD>
                  <TD className="font-mono text-xs">{entry.ip ?? "—"}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )
      ) : null}
      <div className="flex items-center gap-3">
        <Button
          variant="secondary"
          size="sm"
          disabled={page === 0}
          onClick={() => setPage((current) => Math.max(0, current - 1))}
        >
          Newer
        </Button>
        <span className="text-xs text-ink/60">Page {page + 1}</span>
        <Button
          variant="secondary"
          size="sm"
          disabled={(entries.data?.length ?? 0) < (Number(limit) || 50)}
          onClick={() => setPage((current) => current + 1)}
        >
          Older
        </Button>
      </div>
    </div>
  );
}
