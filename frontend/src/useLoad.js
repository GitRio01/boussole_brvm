import { useEffect, useState } from "react";

/** Charge des données asynchrones : { data, error, loading }, relancé quand `deps` change (réponse périmée ignorée). */
export function useLoad(fn, deps) {
  const [state, set] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let live = true;
    set((s) => ({ ...s, loading: true, error: null }));
    fn().then((data) => live && set({ data, error: null, loading: false }))
        .catch((error) => live && set({ data: null, error, loading: false }));
    return () => { live = false; };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return state;
}
