import { useCallback, useEffect, useRef, useState } from 'react';
import { ACCESS_TOKEN_KEY } from '@/lib/axios';

export interface SSEEvent<T = unknown> {
  id: string;
  event: string;
  data: T;
  receivedAt: string;
}

export type SSEConnectionStatus = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed' | 'error';

interface UseSSEOptions<T> {
  enabled?: boolean;
  maxEvents?: number;
  reconnectIntervalMs?: number;
  maxRetries?: number;
  onEvent?: (event: SSEEvent<T>) => void;
}

export function useSSE<T = Record<string, unknown>>(
  url: string | null,
  options: UseSSEOptions<T> = {}
) {
  const {
    enabled = true,
    maxEvents = 100,
    reconnectIntervalMs = 3000,
    maxRetries = 10,
    onEvent,
  } = options;

  const [events, setEvents] = useState<SSEEvent<T>[]>([]);
  const [status, setStatus] = useState<SSEConnectionStatus>('idle');
  const [error, setError] = useState<string | null>(null);

  const retriesRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const clearEvents = useCallback(() => {
    setEvents([]);
  }, []);

  const disconnect = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setStatus('closed');
  }, []);

  const connect = useCallback(async () => {
    if (!url || !enabled) return;

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setStatus(retriesRef.current > 0 ? 'reconnecting' : 'connecting');
    setError(null);

    try {
      const token = localStorage.getItem(ACCESS_TOKEN_KEY);
      const headers: HeadersInit = {
        Accept: 'text/event-stream',
        'Cache-Control': 'no-cache',
      };
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }

      const response = await fetch(url, {
        method: 'GET',
        headers,
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        throw new Error(`SSE connection failed (${response.status})`);
      }

      retriesRef.current = 0;
      setStatus('open');

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split(/\r?\n\r?\n/);
        buffer = chunks.pop() || '';

        for (const chunk of chunks) {
          if (!chunk.trim() || chunk.startsWith(':')) continue;

          let eventName = 'message';
          let eventId = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
          const dataLines: string[] = [];

          for (const line of chunk.split(/\r?\n/)) {
            if (line.startsWith('event:')) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith('id:')) {
              eventId = line.slice(3).trim();
            } else if (line.startsWith('data:')) {
              dataLines.push(line.slice(5).trim());
            }
          }

          if (dataLines.length === 0) continue;
          const rawData = dataLines.join('\n');
          let parsedData: T;
          try {
            parsedData = JSON.parse(rawData) as T;
          } catch {
            parsedData = rawData as unknown as T;
          }

          const sseEvent: SSEEvent<T> = {
            id: eventId,
            event: eventName,
            data: parsedData,
            receivedAt: new Date().toISOString(),
          };

          setEvents((prev) => {
            const next = [...prev, sseEvent];
            return next.length > maxEvents ? next.slice(next.length - maxEvents) : next;
          });
          onEventRef.current?.(sseEvent);
        }
      }

      if (!controller.signal.aborted) {
        throw new Error('SSE stream closed by server');
      }
    } catch (err) {
      if (controller.signal.aborted) return;

      const msg = err instanceof Error ? err.message : 'SSE connection error';
      setError(msg);

      if (retriesRef.current < maxRetries) {
        retriesRef.current += 1;
        setStatus('reconnecting');
        const delay = Math.min(reconnectIntervalMs * Math.pow(1.5, retriesRef.current - 1), 30000);
        reconnectTimerRef.current = window.setTimeout(() => {
          void connect();
        }, delay);
      } else {
        setStatus('error');
      }
    }
  }, [url, enabled, maxEvents, reconnectIntervalMs, maxRetries]);

  useEffect(() => {
    if (!url || !enabled) {
      disconnect();
      setStatus('idle');
      return;
    }

    retriesRef.current = 0;
    void connect();

    return () => {
      disconnect();
    };
  }, [url, enabled, connect, disconnect]);

  return {
    events,
    lastEvent: events.length > 0 ? events[events.length - 1] : null,
    status,
    error,
    clearEvents,
    reconnect: () => {
      retriesRef.current = 0;
      void connect();
    },
    disconnect,
  };
}
