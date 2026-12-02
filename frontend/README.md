# FraudSense Frontend — Financial Cyber Fraud Investigation Console

An AI-native, high-performance financial fraud investigation platform built with **React 18**, **Vite**, and **D3.js**. Designed with a Bloomberg Terminal meets modern dark glassmorphism aesthetic.

## Architecture Overview

- **Core Framework**: React 18 (JavaScript / JSX) + Vite
- **Styling**: Vanilla CSS Design System (`src/index.css`) with CSS custom properties, backdrop filters, and vibrant neon gradients
- **Graph Visualization**: D3.js force-directed physics simulation (`GraphCanvas.jsx`) with dynamic arrow markers and Louvain community highlights
- **Routing**: `react-router-dom` v6 with role-protected route guards
- **State Management**: RoleContext for Maker-Checker dual control (`ANALYST`, `SUPERVISOR`, `HELPDESK`)
- **Real-Time Pipeline**: WebSocket client (`ws://localhost:8000/ws/live-feed`) with auto-reconnecting ticker and realistic mock fallback

## Key Features

1. **Role-Based Access Control (RBAC)**:
   - 💼 **Finance Analyst**: Case triage, triple-check verification, initial decision submission.
   - 🏢 **Supervisor**: Checker-Maker gate concurrence for high-value cases (≥ ₹5,00,000) or syndicate ring members.
   - 🎧 **Help Desk**: Regulatory compliance inquiry and read-only audit log inspection.

2. **Automated Triple-Check Engine**:
   - **Column 1 — Graph DB Check**: Multi-hop ego graph, degree centrality, PageRank, ring scores, and topological anomaly flags.
   - **Column 2 — RAG Policy Check**: Vector-retrieved RBI Master Directions with `[MD-X.X.X]` regulatory citations and confidence gating.
   - **Column 3 — DB Check**: Account transaction velocity, average daily spend, multi-device collusion, and failed challenge heuristics.

3. **Syndicate Graph Intelligence**:
   - Interactive force simulation with zoom/pan, node risk heatmap (Green < 30%, Amber 30-60%, Red ≥ 60%), dashed borders for mule ring members, and detailed entity telemetry drawer.

4. **Live Transaction Ticker**:
   - Streaming feed showing incoming transactions, channel tags (UPI, IMPS, RTGS, NEFT), fraud probabilities, and routing actions (ALLOW, CHALLENGE, HOLD_FOR_REVIEW).

5. **Immutable Audit Trail**:
   - Chronological milestone tracker with expandable cryptographic JSON payloads and action color coding.

## Setup & Running

```bash
cd frontend
npm install
npm run dev
```

The frontend will run on `http://localhost:5173`.
Backend REST API target: `http://localhost:8000`
WebSocket target: `ws://localhost:8000/ws/live-feed`
