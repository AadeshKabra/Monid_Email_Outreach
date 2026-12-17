import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Draft, type DraftCreate, type Person, type SearchCreate, type SearchDetail,
  type Usage } from "./client";

export const keys = {
  usage: ["usage"] as const,
  profile: ["profile"] as const,
  searches: ["searches"] as const,
  search: (id: string) => ["search", id] as const,
  person: (id: string) => ["person", id] as const,
  drafts: (personId: string) => ["drafts", personId] as const,
  gmail: ["gmail"] as const,
};

const isActive = (status: string) => status === "queued" || status === "running";

export function useUsage() {
  return useQuery({
    queryKey: keys.usage,
    queryFn: async () => unwrap(await api.GET("/usage")) as unknown as Usage,
    refetchInterval: 30_000,
  });
}

export function useProfile() {
  return useQuery({ queryKey: keys.profile, queryFn: async () => unwrap(await api.GET("/profile")) });
}

export function useSaveProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (text: string) => unwrap(await api.PUT("/profile", { body: { text } })),
    onSuccess: (p) => qc.setQueryData(keys.profile, p),
  });
}

export function useGmailStatus() {
  return useQuery({ queryKey: keys.gmail, queryFn: async () => unwrap(await api.GET("/gmail/status")) });
}

export function useDisconnectGmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/gmail/disconnect")),
    onSuccess: (st) => qc.setQueryData(keys.gmail, st),
  });
}

export function useSendDraft(personId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (draftId: string) =>
      unwrap(await api.POST("/drafts/{draft_id}/send", { params: { path: { draft_id: draftId } } })),
    onSettled: () => {
      for (const key of [keys.drafts(personId), keys.person(personId), keys.gmail, ["people"], ["people-stats"], ["search"]]) {
        qc.invalidateQueries({ queryKey: key });
      }
    },
  });
}

export type PeopleFilter = "all" | "contacted" | "not_contacted" | "has_email";

export function usePeople(q: string, filter: PeopleFilter, page: number, pageSize = 25) {
  return useQuery({
    queryKey: ["people", q, filter, page],
    queryFn: async () =>
      unwrap(await api.GET("/people", {
        params: { query: { q: q || undefined, filter, limit: pageSize, offset: page * pageSize } },
      })),
    placeholderData: keepPreviousData,
  });
}

export function usePeopleStats() {
  return useQuery({ queryKey: ["people-stats"], queryFn: async () => unwrap(await api.GET("/people/stats")) });
}

export function useSearches() {
  return useQuery({
    queryKey: keys.searches,
    queryFn: async () => unwrap(await api.GET("/searches", { params: { query: { limit: 20 } } })),
  });
}

/** Polls every 2 s while the search runs or any of its people has an email lookup in flight. */
export function useSearch(id: string) {
  return useQuery({
    queryKey: keys.search(id),
    queryFn: async () => unwrap(await api.GET("/searches/{search_id}", { params: { path: { search_id: id } } })),
    refetchInterval: (q) => {
      const d = q.state.data as SearchDetail | undefined;
      if (!d) return false;
      return isActive(d.status) || d.people.some((p) => p.email_status === "pending") ? 2000 : false;
    },
  });
}

export function useCreateSearch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: SearchCreate) => unwrap(await api.POST("/searches", { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.searches });
      qc.invalidateQueries({ queryKey: keys.usage });
    },
  });
}

export function useEnrich(searchId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ personId, force = false }: { personId: string; force?: boolean }) =>
      unwrap(
        await api.POST("/people/{person_id}/enrich", {
          params: { path: { person_id: personId }, query: { force } },
        }),
      ),
    onSettled: (_d, _e, { personId }) => {
      if (searchId) qc.invalidateQueries({ queryKey: keys.search(searchId) });
      qc.invalidateQueries({ queryKey: keys.person(personId) });
      qc.invalidateQueries({ queryKey: keys.usage });
    },
  });
}

/** Polls every 2 s while an email lookup for this person is in flight. */
export function usePerson(id: string) {
  return useQuery({
    queryKey: keys.person(id),
    queryFn: async () => unwrap(await api.GET("/people/{person_id}", { params: { path: { person_id: id } } })),
    refetchInterval: (q) => ((q.state.data as Person | undefined)?.email_status === "pending" ? 2000 : false),
  });
}

export function useDrafts(personId: string) {
  return useQuery({
    queryKey: keys.drafts(personId),
    queryFn: async () =>
      unwrap(await api.GET("/people/{person_id}/drafts", { params: { path: { person_id: personId } } })),
  });
}

export function useCreateDraft(personId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: DraftCreate) =>
      unwrap(await api.POST("/people/{person_id}/drafts", { params: { path: { person_id: personId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.drafts(personId) }),
  });
}

export function useUpdateDraft(personId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...body }: { id: string; subject?: string; body?: string }) =>
      unwrap(await api.PATCH("/drafts/{draft_id}", { params: { path: { draft_id: id } }, body })),
    onSuccess: (d) =>
      qc.setQueryData<Draft[]>(keys.drafts(personId), (old) => old?.map((x) => (x.id === d.id ? d : x))),
  });
}

export function useDeleteDraft(personId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => unwrap(await api.DELETE("/drafts/{draft_id}", { params: { path: { draft_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.drafts(personId) }),
  });
}

export function useContacted(personId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (via: "email" | "linkedin" | null) => {
      const path = { params: { path: { person_id: personId } } };
      return unwrap(via
        ? await api.POST("/people/{person_id}/contacted", { ...path, body: { via } })
        : await api.DELETE("/people/{person_id}/contacted", path));
    },
    onSuccess: (p) => {
      qc.setQueryData(keys.person(personId), p);
      qc.invalidateQueries({ queryKey: ["search"] });
      qc.invalidateQueries({ queryKey: ["people"] });
      qc.invalidateQueries({ queryKey: ["people-stats"] });
    },
  });
}
