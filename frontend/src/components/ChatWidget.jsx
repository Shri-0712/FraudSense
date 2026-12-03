import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import ChatPanel from './ChatPanel';

const SIZE = 56;          // icon diameter
const KEY = 'fraudsense_chat_pos';
const clamp = (p) => ({
  x: Math.min(Math.max(8, p.x), window.innerWidth - SIZE - 8),
  y: Math.min(Math.max(8, p.y), window.innerHeight - SIZE - 8),
});

/** Record on screen -> assistant context, so "this payment" / "this case" resolves. */
function useRouteContext() {
  const { pathname, search } = useLocation();
  return useMemo(() => {
    const p = new URLSearchParams(search);
    const caseM = pathname.match(/^\/cases\/([^/]+)/);
    if (caseM) return { ctx: { case_id: decodeURIComponent(caseM[1]) }, label: `case ${decodeURIComponent(caseM[1])}` };
    const accM = pathname.match(/^\/accounts\/([^/]+)/);
    if (accM) return { ctx: { account_id: decodeURIComponent(accM[1]) }, label: `account ${decodeURIComponent(accM[1])}` };
    if (p.get('tx')) return { ctx: { tx_id: p.get('tx') }, label: `payment ${p.get('tx')}` };
    if (p.get('account')) return { ctx: { account_id: p.get('account') }, label: `account ${p.get('account')}` };
    if (p.get('pattern')) return { ctx: { pattern_id: p.get('pattern') }, label: `pattern ${p.get('pattern')}` };
    return { ctx: {}, label: null };
  }, [pathname, search]);
}

/**
 * Floating assistant: a round icon the user can drag anywhere (position remembered),
 * which opens a small chat window overlaying the current page.
 */
export default function ChatWidget() {
  const { ctx, label } = useRouteContext();
  const [pos, setPos] = useState(() => {
    try { const s = JSON.parse(localStorage.getItem(KEY)); if (s && Number.isFinite(s.x)) return clamp(s); } catch { /* default */ }
    return clamp({ x: window.innerWidth - SIZE - 28, y: window.innerHeight - SIZE - 28 });
  });
  const [open, setOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const drag = useRef(null);

  useEffect(() => {
    const r = () => setPos((p) => clamp(p));
    window.addEventListener('resize', r);
    return () => window.removeEventListener('resize', r);
  }, []);
  useEffect(() => {
    const toggle = () => {
      setPos((p) => clamp(p));
      setOpen((o) => !o);
    };
    window.addEventListener('fraudsense:toggle-assistant', toggle);
    return () => window.removeEventListener('fraudsense:toggle-assistant', toggle);
  }, []);
  useEffect(() => {
    const k = (e) => {
      if (e.key === 'Escape') setOpen(false);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setOpen((o) => !o); }
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, []);

  const onDown = (e) => {
    if (e.button !== 0) return;
    drag.current = { sx: e.clientX, sy: e.clientY, ox: pos.x, oy: pos.y, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.sx; const dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 5) return;   // a click, not a drag
    d.moved = true; setDragging(true);
    d.last = clamp({ x: d.ox + dx, y: d.oy + dy });
    setPos(d.last);
  };
  const onUp = () => {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    if (!d) return;
    if (d.moved) localStorage.setItem(KEY, JSON.stringify(d.last));
    else setOpen((o) => !o);
  };
  const onKey = (e) => {
    const step = e.shiftKey ? 40 : 12;
    const mv = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (mv) { e.preventDefault(); const p = clamp({ x: pos.x + mv[0], y: pos.y + mv[1] }); setPos(p); localStorage.setItem(KEY, JSON.stringify(p)); }
  };

  // place the window next to the icon, on whichever side has room
  const PW = Math.min(400, window.innerWidth - 24);
  const PH = Math.min(580, window.innerHeight - 24);
  const below = window.innerHeight - (pos.y + SIZE + 10) - 12 >= PH;
  const above = pos.y - 10 - 12 >= PH;
  let left; let top;
  if (below || above) {                       // open under / over the icon
    left = pos.x + SIZE / 2 > window.innerWidth / 2 ? pos.x + SIZE - PW : pos.x;
    top = below ? pos.y + SIZE + 10 : pos.y - PH - 10;
  } else {                                    // not enough height: open beside it
    left = pos.x + SIZE + 10 + PW <= window.innerWidth - 12 ? pos.x + SIZE + 10 : pos.x - PW - 10;
    top = pos.y + SIZE / 2 - PH / 2;
  }
  const panelStyle = { width: PW, height: PH, left: Math.min(Math.max(12, left), window.innerWidth - PW - 12), top: Math.min(Math.max(12, top), window.innerHeight - PH - 12) };

  // one assistant for the whole app: mounted once outside the routes, so it shows on every page and keeps its conversation
  return (
    <div className="chatw">
      <div className={`chatw-panel ${open ? 'open' : ''}`} style={panelStyle} role="dialog" aria-label="FraudSense assistant" aria-hidden={!open}>
        <div className="chatw-head">
          <div><strong>FraudSense assistant</strong><span>{label ? `Context: ${label}` : 'Policy · app guide · model · data'}</span></div>
          <button type="button" className="chatw-close" onClick={() => setOpen(false)} aria-label="Close assistant">×</button>
        </div>
        <ChatPanel context={ctx} contextLabel={label} autoFocus={open} />
      </div>
      <button type="button" className={`chatw-fab ${open ? 'open' : ''} ${dragging ? 'dragging' : ''}`} style={{ left: pos.x, top: pos.y, width: SIZE, height: SIZE }}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onKeyDown={onKey}
        aria-label={open ? 'Close assistant (drag to move)' : 'Open assistant (drag to move)'} title="Assistant · drag to move">
        {open ? '×' : (
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.4A8 8 0 1 1 21 12z" /><path d="M8.5 10.5h7M8.5 13.5h4.5" />
          </svg>
        )}
      </button>
      {!open && !dragging && (
        <span className={`chatw-label ${pos.x + SIZE / 2 > window.innerWidth / 2 ? 'left' : 'right'}`}
          style={{ top: pos.y + SIZE / 2, ...(pos.x + SIZE / 2 > window.innerWidth / 2 ? { right: window.innerWidth - pos.x + 10 } : { left: pos.x + SIZE + 10 }) }}>
          Ask FraudSense AI
        </span>
      )}
    </div>
  );
}
