import type { CustomerMeOut, StorefrontConfig, TenantPublic } from "@atelier/api-types";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError, api } from "./api";

export function useTenant() {
  return useQuery({
    queryKey: ["tenant"],
    queryFn: () => api.get<TenantPublic>("/storefront/tenant"),
    staleTime: Infinity,
  });
}

export function useConfig() {
  return useQuery({
    queryKey: ["config"],
    queryFn: () => api.get<StorefrontConfig>("/storefront/config"),
    staleTime: Infinity,
  });
}

/** The signed-in customer, or null when there is no session (401). */
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async (): Promise<CustomerMeOut | null> => {
      try {
        return await api.get<CustomerMeOut>("/auth/customer/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    retry: false,
  });
}

export function useDebouncedValue<T>(value: T, delayMs = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
