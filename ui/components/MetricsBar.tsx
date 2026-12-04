"use client";

import { useEffect, useState } from "react";
import { api, formatBytes, type AgentEvent, type Runtime, type StepMetrics } from "@/lib/api";

/** Live speed figures for the open session (review E2): tokens/s, step time, context use, GPU placement. */
export function MetricsBar({ events, active, model }: { events: AgentEvent[]; active: boolean; model: string }) {
  const [rt, setRt] = useState<Runtime | null>(null);
  const steps = events.filter((e) => e.kind === "metrics").map((e) => e.data as unknown as StepMetrics);

  useEffect(() => {
    let stop = false;
    const tick = () => api.runtime().then((r) => !stop && setRt(r)).catch(() => {});
    tick();
    if (!active) return () => { stop = true; };
    const id = setInterval(tick, 5000);
    return () => { stop = true; clearInterval(id); };
  }, [active]);

  if (!steps.length && !rt?.loaded.length) return null;
  const last = steps[steps.length - 1];
  const genTotal = steps.reduce((a, s) => a + s.gen_tokens, 0);
  const secTotal = steps.reduce((a, s) => a + s.seconds, 0);
  const rates = steps.filter((s) => s.tokens_per_s > 0);
  const avgRate = rates.length ? rates.reduce((a, s) => a + s.tokens_per_s, 0) / rates.length : 0;
  const ctxPct = last && last.num_ctx ? Math.min(100, Math.round((100 * last.prompt_tokens) / last.num_ctx)) : 0;
  const loaded = rt?.loaded.find((m) => m.name === model) ?? rt?.loaded[0];

  return (
    <div className="metrics" aria-label="Performance">
      {last && (
        <>
          <span title="Generation speed of the last step (average over the session)">
            <b>{last.tokens_per_s.toFixed(1)}</b> tok/s <span className="dim">(avg {avgRate.toFixed(1)})</span>
          </span>
          <span title="Time of the last model step">step {last.step}: <b>{last.seconds.toFixed(1)} s</b></span>
          <span title="Prompt tokens of the last step compared with the context limit">
            context <b>{last.prompt_tokens}</b>/{last.num_ctx}
            <span className={`meter ${ctxPct > 85 ? "hot" : ""}`}><span style={{ width: `${ctxPct}%` }} /></span>
          </span>
          <span title="Tokens generated and model time in this session">{genTotal} tokens · {Math.round(secTotal)} s total</span>
          {last.truncated && <span className="warnline">step hit the token cap</span>}
        </>
      )}
      {loaded && (
        <span title={`${loaded.name}: ${formatBytes(loaded.vram_bytes)} of ${formatBytes(loaded.size_bytes)} in GPU memory`}
          className={loaded.gpu_percent < 100 ? "warnline" : ""}>
          {loaded.gpu_percent >= 100 ? "100% GPU" : `${loaded.gpu_percent}% GPU / ${100 - loaded.gpu_percent}% CPU`}
        </span>
      )}
    </div>
  );
}
