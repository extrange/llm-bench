import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { EventRow } from "./types";

export function useLiveInvalidation(): "connected" | "reconnecting" {
  const queryClient = useQueryClient();
  const [state, setState] = useState<"connected" | "reconnecting">("reconnecting");

  useEffect(() => {
    const source = new EventSource("/api/v1/events");
    source.onopen = () => setState("connected");
    source.onerror = () => setState("reconnecting");
    source.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as EventRow;
        if (data.source === "model") return;
        void queryClient.invalidateQueries();
      } catch {
        // ignore malformed event
      }
    };
    return () => source.close();
  }, [queryClient]);

  return state;
}

export function useRunEventStream(runId: number, initialAfterId: number | null) {
  const [events, setEvents] = useState<EventRow[]>([]);
  const seen = useRef<Set<number>>(new Set());
  const [connected, setConnected] = useState(false);
  const queryClient = useQueryClient();

  useEffect(() => {
    setEvents([]);
    seen.current = new Set();
  }, [runId]);

  useEffect(() => {
    if (initialAfterId === null) return;
    const params = new URLSearchParams({
      run_id: String(runId),
      include_model: "true",
      after_id: String(initialAfterId),
    });
    const source = new EventSource(`/api/v1/events?${params}`);
    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false);
    source.onmessage = (event) => {
      try {
        const row = JSON.parse(event.data) as EventRow;
        if (seen.current.has(row.id)) return;
        seen.current.add(row.id);
        if (row.source === "model") {
          setEvents((current) => {
            const next = [...current, row];
            return next.length > 8000 ? next.slice(next.length - 8000) : next;
          });
        } else {
          void queryClient.invalidateQueries();
        }
      } catch {
        // ignore
      }
    };
    return () => source.close();
  }, [runId, initialAfterId, queryClient]);

  const addHistory = useCallback((rows: EventRow[]) => {
    setEvents((current) => {
      const map = new Map<number, EventRow>();
      for (const row of [...rows, ...current]) map.set(row.id, row);
      return [...map.values()].sort((a, b) => a.id - b.id);
    });
    for (const row of rows) seen.current.add(row.id);
  }, []);

  return { events, connected, addHistory };
}
