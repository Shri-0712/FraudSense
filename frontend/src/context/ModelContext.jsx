import React, { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../api';

const ModelContext = createContext({ status: null, error: '', thresholds: null });

/** Loads the deployed model's status once (version, routing thresholds) for the whole app. */
export function ModelProvider({ children }) {
  const [state, setState] = useState({ status: null, error: '', thresholds: null });
  useEffect(() => {
    let alive = true;
    const load = () => api.modelStatus()
      .then((s) => alive && setState({ status: s, error: s.scenario_scored_live ? '' : (s.message || 'Model not loaded'), thresholds: s.thresholds }))
      .catch((e) => alive && setState((cur) => ({ ...cur, error: `API unreachable at ${e.message}. Start it with: uvicorn app.api_server:app` })));
    load();
    const t = setInterval(load, 30000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return <ModelContext.Provider value={state}>{children}</ModelContext.Provider>;
}

export const useModel = () => useContext(ModelContext);
export const useThresholds = () => useContext(ModelContext).thresholds;
