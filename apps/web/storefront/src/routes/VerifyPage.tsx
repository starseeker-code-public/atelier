import { Card, CardContent, CardHeader, CardTitle } from "@atelier/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearch } from "@tanstack/react-router";
import { useEffect } from "react";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { api } from "../lib/api";

export function VerifyPage() {
  const search = useSearch({ strict: false });
  const token = typeof search.token === "string" ? search.token : "";
  const queryClient = useQueryClient();

  const verify = useQuery({
    queryKey: ["verify", token],
    enabled: token.length > 0,
    retry: false,
    staleTime: Infinity,
    queryFn: async () => {
      await api.post<undefined>("/auth/verify", { token });
      return true;
    },
  });

  useEffect(() => {
    if (verify.data) void queryClient.invalidateQueries({ queryKey: ["me"] });
  }, [verify.data, queryClient]);

  return (
    <div className="mx-auto max-w-md">
      <Card>
        <CardHeader>
          <CardTitle>Email verification</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {!token ? (
            <p className="text-ink/70">
              This link is missing its verification token. Please use the link from your email.
            </p>
          ) : verify.isPending ? (
            <PageSpinner />
          ) : verify.isError ? (
            <>
              <ErrorNote error={verify.error} />
              <p className="text-ink/60">
                The link may have expired — sign in and request a new one.
              </p>
            </>
          ) : (
            <p role="status" className="text-emerald-800">
              Your email is verified. You are all set.
            </p>
          )}
          <Link to="/account" className="inline-block text-brand underline">
            Go to your account
          </Link>
        </CardContent>
      </Card>
    </div>
  );
}
