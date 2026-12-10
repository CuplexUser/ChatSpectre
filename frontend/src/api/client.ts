import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import type {
  AnalysisRun,
  AuthorDetail,
  AuthorPage,
  Channel,
  ChannelOverlap,
  Chapter,
  Cluster,
  ClusterDetail,
  CrossChannelAuthor,
  Job,
  Page,
  ParamValues,
  PeriEvent,
  Rescore,
  Ring,
  Rings,
  RunSettings,
  Stats,
  Stream,
  StreamDetail,
  StreamMessage,
  Timeline,
  TuningMeta,
  TuningSignals,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

function withQuery(path: string, params?: Params): string {
  if (!params) return path;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `${path}?${s}` : path;
}

export async function api<T>(path: string, init?: RequestInit & { params?: Params; json?: unknown }): Promise<T> {
  const { params, json, ...rest } = init ?? {};
  const resp = await fetch(withQuery(path, params), {
    ...rest,
    headers: json !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!resp.ok) {
    let message = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(resp.status, message);
  }
  return resp.json() as Promise<T>;
}

const get = <T>(path: string, params?: Params) => () => api<T>(path, { params });

// --- Queries ------------------------------------------------------------------------------------------------

export const useStats = () =>
  useQuery({ queryKey: ["stats"], queryFn: get<Stats>("/api/stats"), refetchInterval: 5000 });

export const useJobs = () =>
  useQuery({ queryKey: ["jobs"], queryFn: get<Job[]>("/api/jobs"), refetchInterval: 5000 });

export const useChannels = () =>
  useQuery({ queryKey: ["channels"], queryFn: get<Channel[]>("/api/channels"), refetchInterval: 15000 });

export const useStreams = (params: { channel_id?: string; status?: string }) =>
  useQuery({
    queryKey: ["streams", params],
    queryFn: get<Stream[]>("/api/streams", params),
    refetchInterval: 5000,
  });

export const useStream = (videoId: string) =>
  useQuery({
    queryKey: ["stream", videoId],
    queryFn: get<StreamDetail>(`/api/streams/${videoId}`),
    refetchInterval: 5000,
  });

export const useTimeline = (videoId: string, bucketS: number) =>
  useQuery({
    queryKey: ["timeline", videoId, bucketS],
    queryFn: get<Timeline>(`/api/streams/${videoId}/timeline`, { bucket_s: bucketS }),
    refetchInterval: 10000,
  });

export const usePeriEvent = (videoId: string) =>
  useQuery({ queryKey: ["peri", videoId], queryFn: get<PeriEvent>(`/api/streams/${videoId}/peri-event`) });

/** The first or last 5,000 messages of a stream. `polling` refreshes them while a recording is adding more. */
export const useStreamMessages = (videoId: string, flaggedOnly: boolean, order: "asc" | "desc", polling: boolean) =>
  useQuery({
    queryKey: ["messages", videoId, flaggedOnly, order],
    queryFn: get<StreamMessage[]>(`/api/streams/${videoId}/messages`, { limit: 5000, flagged_only: flaggedOnly, order }),
    placeholderData: keepPreviousData,
    refetchInterval: polling ? 5000 : false,
  });

export interface AuthorQuery {
  flagged_only?: boolean;
  search?: string;
  video_id?: string;
  /** JSON list of {field, operator, value} column filters. */
  filters?: string;
  sort?: string;
  order?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export const useAuthors = (q: AuthorQuery) =>
  useQuery({
    queryKey: ["authors", q],
    queryFn: get<AuthorPage>("/api/authors", { ...q }),
    placeholderData: (prev) => prev,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

export const useAuthor = (authorId: string) =>
  useQuery({ queryKey: ["author", authorId], queryFn: get<AuthorDetail>(`/api/authors/${authorId}`) });

export interface ClusterQuery {
  min_authors?: number;
  search?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

export const useClusters = (q: ClusterQuery) =>
  useQuery({
    queryKey: ["clusters", q],
    queryFn: get<Page<Cluster>>("/api/clusters", { ...q }),
    placeholderData: (prev) => prev,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

export const useCluster = (clusterId: string) =>
  useQuery({ queryKey: ["cluster", clusterId], queryFn: get<ClusterDetail>(`/api/clusters/${clusterId}`) });

export const useChannelOverlap = (flaggedOnly: boolean) =>
  useQuery({
    queryKey: ["overlap", "channels", flaggedOnly],
    queryFn: get<ChannelOverlap>("/api/overlap/channels", { flagged_only: flaggedOnly }),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

export const useCrossChannelAuthors = (minChannels: number) =>
  useQuery({
    queryKey: ["overlap", "authors", minChannels],
    queryFn: get<{ run_id: number; flag_score: number; items: CrossChannelAuthor[] }>("/api/overlap/authors", {
      min_channels: minChannels,
    }),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

export const useRuns = () =>
  useQuery({
    queryKey: ["runs"],
    queryFn: get<AnalysisRun[]>("/api/analysis/runs"),
    refetchInterval: (query) => (query.state.data?.some((r) => r.status === "running") ? 2000 : 15000),
  });

export const useRings = () =>
  useQuery({ queryKey: ["rings"], queryFn: get<Rings>("/api/rings"), retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2 });

export const useAuthorRing = (authorId: string) =>
  useQuery({ queryKey: ["author-ring", authorId], queryFn: get<Ring | null>(`/api/authors/${authorId}/ring`) });

export const useTuning = () =>
  useQuery({ queryKey: ["tuning"], queryFn: get<TuningMeta>("/api/tuning"), retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2 });

export const useTuningSignals = (runId: number | undefined) =>
  useQuery({
    queryKey: ["tuning-signals", runId],
    queryFn: get<TuningSignals>("/api/tuning/signals", { run_id: runId }),
    enabled: runId !== undefined,
    staleTime: Infinity,
  });

export const useRescore = (runId: number | undefined, params: Partial<ParamValues>) =>
  useQuery({
    queryKey: ["rescore", runId, params],
    queryFn: () => api<Rescore>("/api/tuning/rescore", { method: "POST", json: { run_id: runId, params } }),
    enabled: runId !== undefined,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });

/** The settings a new run starts with: those of the latest finished run. */
export const useRunSettings = (latestRun: number | undefined) =>
  useQuery({ queryKey: ["run-settings", latestRun], queryFn: get<RunSettings>("/api/analysis/settings") });

// --- Mutations ----------------------------------------------------------------------------------------------

function useAction<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  invalidate: QueryKey[],
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(invalidate.map((key) => qc.invalidateQueries({ queryKey: key }))),
  });
}

export const useAddChannel = () =>
  useAction((value: string) => api<Channel>("/api/channels", { method: "POST", json: { value } }), [
    ["channels"],
    ["stats"],
  ]);

export const useSetTracked = () =>
  useAction(
    ({ channelId, tracked }: { channelId: string; tracked: boolean }) =>
      api(`/api/channels/${channelId}`, { method: "PATCH", json: { tracked } }),
    [["channels"]],
  );

export const useDeleteChannel = () =>
  useAction((channelId: string) => api(`/api/channels/${channelId}`, { method: "DELETE" }), [
    ["channels"],
    ["streams"],
    ["stats"],
  ]);

export const useRefreshChannel = () =>
  useAction((channelId: string) => api(`/api/channels/${channelId}/refresh`, { method: "POST" }), [["jobs"]]);

/** True once every older stream of the channel has been loaded (live-streams playlist, or uploads as fallback). */
export const olderStreamsLoaded = (c: Channel) =>
  c.live_backfill_token === "END" || (c.live_backfill_token === "NONE" && c.backfill_token === "END");

export const useBackfillChannel = () =>
  useAction(
    ({ channelId, pages }: { channelId: string; pages: number }) =>
      api(`/api/channels/${channelId}/backfill`, { method: "POST", json: { pages } }),
    [["jobs"]],
  );

export const useRecord = () =>
  useAction((videoId: string) => api(`/api/streams/${videoId}/record`, { method: "POST" }), [
    ["streams"],
    ["stream"],
  ]);

export const useStopRecording = () =>
  useAction((videoId: string) => api(`/api/streams/${videoId}/stop`, { method: "POST" }), [
    ["streams"],
    ["stream"],
  ]);

export const useAddChapter = (videoId: string) =>
  useAction(
    (body: { start_ms: number; label: string }) =>
      api<Chapter>(`/api/streams/${videoId}/chapters`, { method: "POST", json: body }),
    [["stream", videoId], ["peri", videoId]],
  );

export const useDeleteChapter = (videoId: string) =>
  useAction((chapterId: number) => api(`/api/chapters/${chapterId}`, { method: "DELETE" }), [
    ["stream", videoId],
    ["peri", videoId],
  ]);

export const useChaptersFromDescription = (videoId: string) =>
  useAction(
    () => api<Chapter[]>(`/api/streams/${videoId}/chapters/from-description`, { method: "POST" }),
    [["stream", videoId], ["peri", videoId]],
  );

/** Start a run with the latest run's settings, or with the given ones. */
export const useStartRun = () =>
  useAction(
    (params: Record<string, unknown> | undefined) =>
      api<{ run_id: number }>("/api/analysis/runs", { method: "POST", json: { params } }),
    [["runs"], ["jobs"], ["tuning"], ["rings"]],
  );

export const useEnrich = () =>
  useAction(() => api("/api/enrich", { method: "POST" }), [["jobs"]]);
