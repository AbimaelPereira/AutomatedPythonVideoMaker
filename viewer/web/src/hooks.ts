import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getText, HttpError } from "./api";

const BUSY_MS = 3000;
const IDLE_MS = 30000;
const RETRY_MS = 10000;

/* Estado global do indicador (ao vivo / offline), alimentado por cada leitura ativa. */
type Signal = { busy: boolean; offline: boolean };
const signals = new Map<symbol, Signal>();
const listeners = new Set<() => void>();
let snapshot: Signal = { busy: false, offline: false };

function publish(id: symbol, value: Signal | null) {
  if (value) signals.set(id, value);
  else signals.delete(id);
  const all = [...signals.values()];
  const next = { busy: all.some((s) => s.busy), offline: all.some((s) => s.offline) };
  if (next.busy !== snapshot.busy || next.offline !== snapshot.offline) {
    snapshot = next;
    listeners.forEach((l) => l());
  }
}

export function useLiveSignal(): Signal {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => snapshot,
  );
}

export interface Resource<T> {
  data: T | null;
  error: HttpError | null;
  offline: boolean;
  /** `data` ainda é da consulta anterior (ex.: filtro recém-trocado). */
  stale: boolean;
}

/**
 * Leitura periódica: 3 s enquanto há produção, 30 s parado, 10 s após falha de rede.
 * Pausa com a aba escondida. Nunca descarta o dado já mostrado.
 */
export function usePoll<T>(path: string, isBusy: (data: T) => boolean = () => false): Resource<T> {
  const [state, setState] = useState<Resource<T> & { path: string }>({
    path,
    data: null,
    error: null,
    offline: false,
    stale: false,
  });
  const busyRef = useRef(isBusy);
  busyRef.current = isBusy;

  useEffect(() => {
    const id = Symbol(path);
    const controller = new AbortController();
    let timer: number | undefined;
    let running = false;
    let done = false;
    let lastText: string | null = null;
    let busy = false;

    async function tick() {
      window.clearTimeout(timer);
      if (done || running || document.visibilityState === "hidden") return;
      running = true;
      let wait = IDLE_MS;
      try {
        const text = await getText(path, controller.signal);
        if (done) return;
        if (text !== lastText) {
          lastText = text;
          const data = JSON.parse(text) as T;
          busy = busyRef.current(data);
          setState({ path, data, error: null, offline: false, stale: false });
        } else {
          setState((s) => (s.offline || s.error ? { ...s, error: null, offline: false } : s));
        }
        publish(id, { busy, offline: false });
        wait = busy ? BUSY_MS : IDLE_MS;
      } catch (e) {
        if (done) return;
        const http = e instanceof HttpError && e.status < 500 ? e : null;
        lastText = null;
        setState((s) => ({ ...s, error: http, offline: !http }));
        publish(id, { busy: false, offline: !http });
        wait = http ? IDLE_MS : RETRY_MS;
      } finally {
        running = false;
      }
      if (!done) timer = window.setTimeout(tick, wait);
    }

    const onVisibility = () => {
      if (document.visibilityState === "hidden") window.clearTimeout(timer);
      else void tick();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void tick();

    return () => {
      done = true;
      controller.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      publish(id, null);
    };
  }, [path]);

  return state.path === path ? state : { ...state, error: null, stale: true };
}

/** Lê uma vez e relê só quando `version` muda (abas que seguem o updated_at do conteúdo). */
export function useVersioned<T>(path: string, version: string): Resource<T> {
  const [state, setState] = useState<Resource<T>>({ data: null, error: null, offline: false, stale: false });

  useEffect(() => {
    const id = Symbol(path);
    const controller = new AbortController();
    let timer: number | undefined;
    let done = false;

    async function load() {
      try {
        const data = JSON.parse(await getText(path, controller.signal)) as T;
        if (done) return;
        setState({ data, error: null, offline: false, stale: false });
        publish(id, null);
      } catch (e) {
        if (done) return;
        const http = e instanceof HttpError && e.status < 500 ? e : null;
        setState((s) => ({ ...s, error: http, offline: !http }));
        publish(id, { busy: false, offline: !http });
        if (!http) timer = window.setTimeout(load, RETRY_MS);
      }
    }
    void load();

    return () => {
      done = true;
      controller.abort();
      window.clearTimeout(timer);
      publish(id, null);
    };
  }, [path, version]);

  return state;
}
