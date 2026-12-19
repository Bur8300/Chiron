import { useEffect, useRef } from "react";

// Each action belongs to the current course, job or question.
export function useMaterialRequest() {
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => current.current?.abort(), []);
  return () => {
    current.current?.abort();
    current.current = new AbortController();
    return current.current.signal;
  };
}
