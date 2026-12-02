import React from 'react';
import { PATTERN_COLORS, PATTERN_LABEL, pct } from '../api';

/** Why the model decided what it did: attribution bars, patterns, policy clauses. */
export default function ReasonPanel({ reasons, onPattern, activePattern, compact = false }) {
  if (!reasons) return <p className="quiet-line">No reasoning recorded for this payment.</p>;
  const attrs = (reasons.attributions || []).filter((a) => Math.abs(a.delta) >= 0.0005);
  const maxAbs = Math.max(0.0001, ...attrs.map((a) => Math.abs(a.delta)));
  const shown = compact ? attrs.slice(0, 5) : attrs;
  return (
    <div className="reason-panel">
      <div className="reason-headline">
        <strong>{reasons.headline}</strong>
        <span className="count-chip">Conformal set {'{'}{(reasons.conformal_set || []).join(', ') || '∅'}{'}'}</span>
        <span className={`risk-tag risk-${(reasons.risk_band || '').toLowerCase()}`}>{reasons.risk_band}</span>
      </div>
      <p className="reason-decision">{reasons.decision_reason}</p>

      <h4 className="reason-h">What moved the risk score</h4>
      <p className="source-note">Each bar is the drop in calibrated risk when that signal is replaced by its typical legitimate value (occlusion on the deployed model). Right = raised risk, left = lowered it.</p>
      <div className="attr-list" role="table" aria-label="Risk attributions">
        {shown.map((a) => {
          const w = (Math.abs(a.delta) / maxAbs) * 50;
          const up = a.delta > 0;
          return (
            <div className="attr-row" role="row" key={a.group}>
              <div className="attr-label" role="cell">
                <b>{a.label}</b>
                <small>{a.text}</small>
              </div>
              <div className="attr-bar" role="cell" aria-label={`${up ? '+' : '−'}${(Math.abs(a.delta) * 100).toFixed(2)} points`}>
                <span className="attr-axis" />
                <span className={`attr-fill ${up ? 'up' : 'down'}`} style={up ? { left: '50%', width: `${w}%` } : { right: '50%', width: `${w}%` }} />
              </div>
              <div className="attr-val mono" role="cell">{up ? '+' : '−'}{(Math.abs(a.delta) * 100).toFixed(2)} pts</div>
            </div>
          );
        })}
        {shown.length === 0 && <p className="quiet-line">No single signal changes the score by more than 0.05 points; the score reflects many small effects.</p>}
      </div>

      {(reasons.patterns || []).length > 0 && (
        <>
          <h4 className="reason-h">Money-movement structures around this payment</h4>
          <div className="pattern-reasons">
            {reasons.patterns.map((p) => (
              <button type="button" key={p.pattern_id || p.summary}
                className={`pattern-reason ${activePattern && activePattern === p.pattern_id ? 'on' : ''}`}
                onClick={() => onPattern?.(p.pattern_id)} disabled={!onPattern}>
                <span className="pattern-dot" style={{ background: PATTERN_COLORS[p.type] }} />
                <span><b>{PATTERN_LABEL[p.type] || p.type}</b> · strength {pct(p.score, 0)}<small>{p.summary}</small></span>
              </button>
            ))}
          </div>
        </>
      )}

      {(reasons.policy_clauses || []).length > 0 && (
        <p className="reason-clauses">Policy references: {reasons.policy_clauses.map((c) => <span className="clause-tag mono" key={c}>{c}</span>)}</p>
      )}
    </div>
  );
}
