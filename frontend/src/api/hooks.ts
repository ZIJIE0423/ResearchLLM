import { useCallback, useEffect, useRef, useState } from 'react';
import type { DependencyList } from 'react';

export function useAsync<T>(loader: () => Promise<T>, deps: DependencyList) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const loaderRef = useRef(loader);
  const requestId = useRef(0);
  loaderRef.current = loader;

  const reload = useCallback(async () => {
    const currentRequest = ++requestId.current;
    setLoading(true);
    setError(null);
    try {
      const result = await loaderRef.current();
      if (currentRequest === requestId.current) setData(result);
      return result;
    } catch (caught) {
      if (currentRequest === requestId.current) setError(caught instanceof Error ? caught : new Error(String(caught)));
      return null;
    } finally {
      if (currentRequest === requestId.current) setLoading(false);
    }
  }, deps);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, loading, error, reload, setData };
}
