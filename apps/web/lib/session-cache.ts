type CacheEntry = {
  value: unknown;
  expiresAt: number;
};

type InFlightEntry = {
  promise: Promise<unknown>;
  generation: number;
};

const cache = new Map<string, CacheEntry>();
const inFlight = new Map<string, InFlightEntry>();
let generation = 0;

export function cached<T>(
  key: string,
  ttlMs: number,
  loader: () => Promise<T>,
): Promise<T> {
  const now = Date.now();
  const hit = cache.get(key);
  if (hit && hit.expiresAt > now) {
    return Promise.resolve(hit.value as T);
  }
  if (hit) {
    cache.delete(key);
  }

  const pending = inFlight.get(key);
  if (pending) {
    return pending.promise as Promise<T>;
  }

  const requestGeneration = generation;
  let resolveRequest!: (value: T) => void;
  let rejectRequest!: (reason?: unknown) => void;
  const request = new Promise<T>((resolve, reject) => {
    resolveRequest = resolve;
    rejectRequest = reject;
  });
  const entry: InFlightEntry = {
    promise: request,
    generation: requestGeneration,
  };
  inFlight.set(key, entry);

  void (async () => {
    try {
      const value = await loader();
      if (generation === requestGeneration) {
        cache.set(key, { value, expiresAt: Date.now() + ttlMs });
      }
      if (inFlight.get(key) === entry) {
        inFlight.delete(key);
      }
      resolveRequest(value);
    } catch (error) {
      if (inFlight.get(key) === entry) {
        inFlight.delete(key);
      }
      rejectRequest(error);
    }
  })();

  return request;
}

export function invalidateCache(prefix?: string): void {
  generation += 1;
  if (!prefix) {
    cache.clear();
    inFlight.clear();
    return;
  }

  for (const key of Array.from(cache.keys())) {
    if (key.startsWith(prefix)) {
      cache.delete(key);
    }
  }
  for (const key of Array.from(inFlight.keys())) {
    if (key.startsWith(prefix)) {
      inFlight.delete(key);
    }
  }
}

export function clearSessionCache(): void {
  invalidateCache();
}
