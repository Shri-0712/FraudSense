import React, { useMemo, useState } from 'react';
import { formatDate } from '../api';

/**
 * Payments per hour for the edges in view (single series → no legend box; title names it).
 * Bars that contain payments of the highlighted pattern are drawn in the accent ink; a burst shows as a spike.
 */
export default function ActivityTimeline({ edges, highlightEdges, cursorTs, height = 96 }) {
  const [hover, setHover] = useState(null);
  const hl = useMemo(() => new Set(highlightEdges || []), [highlightEdges]);
  const bins = useMemo(() => {
    if (!edges?.length) return [];
    const toHour = (ts) => Math.floor(new Date(String(ts).replace(' ', 'T')).getTime() / 3.6e6);
    const hours = edges.map((e) => toHour(e.ts));
    const lo = Math.min(...hours); const hi = Math.max(...hours);
    if (hi - lo > 24 * 21) return [];
    const out = Array.from({ length: hi - lo + 1 }, (_, i) => ({ hour: lo + i, n: 0, hl: 0, risky: 0 }));
    edges.forEach((e, i) => {
      const b = out[hours[i] - lo];
      b.n += 1;
      if (hl.has(e.event_id)) b.hl += 1;
      if (e.action === 'HOLD_FOR_REVIEW') b.risky += 1;
    });
    return out;
  }, [edges, hl]);
  if (bins.length < 2) return null;
  const max = Math.max(...bins.map((b) => b.n));
  const W = 1000; const H = height; const pad = 18;
  const bw = W / bins.length;
  const cursorHour = cursorTs ? Math.floor(new Date(String(cursorTs).replace(' ', 'T')).getTime() / 3.6e6) : null;
  const label = (h) => formatDate(new Date(h * 3.6e6).toISOString());
  return (
    <figure className="activity-timeline">
      <figcaption>Payments per hour in view{hl.size ? ' · highlighted pattern in accent' : ''} · peak {max}/h</figcaption>
      <div className="activity-plot">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label="Payments per hour">
          <line x1={0} x2={W} y1={H - pad} y2={H - pad} className="activity-axis" />
          {bins.map((b, i) => {
            const h = b.n ? Math.max(2, ((H - pad - 4) * b.n) / max) : 0;
            const hh = b.hl ? Math.max(2, ((H - pad - 4) * b.hl) / max) : 0;
            const x = i * bw + Math.min(1, bw * 0.1);
            const w = Math.max(1, bw - Math.min(2, bw * 0.2));
            return (
              <g key={b.hour} onMouseEnter={() => setHover(b)} onMouseLeave={() => setHover(null)}>
                <rect x={i * bw} y={0} width={bw} height={H} fill="transparent" />
                {h > 0 && <rect x={x} y={H - pad - h} width={w} height={h} rx={Math.min(2, w / 2)} className="activity-bar" />}
                {hh > 0 && <rect x={x} y={H - pad - hh} width={w} height={hh} rx={Math.min(2, w / 2)} className="activity-bar-hl" />}
              </g>
            );
          })}
          {cursorHour !== null && cursorHour >= bins[0].hour && (
            <line x1={(cursorHour - bins[0].hour + 0.5) * bw} x2={(cursorHour - bins[0].hour + 0.5) * bw} y1={0} y2={H - pad} className="activity-cursor" />
          )}
        </svg>
        <div className="activity-ticks"><span>{label(bins[0].hour)}</span><span>{label(bins[bins.length - 1].hour)}</span></div>
        {hover && <div className="activity-tip" role="status">{label(hover.hour)} · {hover.n} payment{hover.n === 1 ? '' : 's'}{hover.hl ? ` · ${hover.hl} in pattern` : ''}{hover.risky ? ` · ${hover.risky} held` : ''}</div>}
      </div>
    </figure>
  );
}
