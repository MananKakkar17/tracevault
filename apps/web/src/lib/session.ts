/** Who is signed in, and wiping everything when that changes. */

import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useChat } from "../store/chat";
import { api, ApiError, type Me, whenSessionEnds } from "./api";

export const meKey = ["me"] as const;

export function createQueryClient(): QueryClient {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnWindowFocus: false, staleTime: 30_000 },
    },
  });
  whenSessionEnds(() => forgetUser(client));
  return client;
}

/** Remove all of one person's data, so the next person on this browser never sees it. */
export function forgetUser(client: QueryClient): void {
  useChat.getState().reset();
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== meKey[0] });
  client.setQueryData(meKey, null);
}

export function useMe() {
  return useQuery<Me | null>({
    queryKey: meKey,
    queryFn: async () => {
      try {
        return await api.me();
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
}

export function useSignOut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSettled: () => forgetUser(client),
  });
}
