"""
The assistant pipeline. One call = one pass through these modules (ids match the UI flow):

  query -> guard_in -> router -> cache
     document path : expand (HyDE-style) -> vector + bm25 -> rrf -> rerank -> crag [-> reformulate -> retry]
     structured path: schema -> sqlgen -> sqlexec
     record path    : record (the payment / case the user is looking at)
  -> generate -> critique [-> regenerate] -> guard_out -> cache_write -> response

No external LLM is called. HyDE needs a generator, so query expansion uses the domain glossary
plus pseudo-relevance feedback, and generation is extractive (it selects and cites retrieved
sentences). The trace marks those steps as "fallback" so the UI never overstates what ran.
"""
from __future__ import annotations

import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable

import numpy as np

from .knowledge import Doc, build_corpus
from .retrieval import GLOSSARY, HybridIndex, tokens
from .sqlpath import SCHEMA, SQLError, execute, generate_sql, plan, validate, TX_RE, CASE_RE, ACC_RE

CRAG_CORRECT = 1.0       # cross-encoder logit of the best passage
CRAG_AMBIGUOUS = -3.0
SENT_FLOOR = -2.5        # minimum sentence relevance kept in an extractive answer
CACHE_SIM = 0.96

INJECTION = re.compile(r"ignore (all |any )?(previous|prior|above) (instructions|rules)|system prompt|jailbreak|"
                       r"you are now|act as (an? )?(dan|unrestricted)|reveal (your|the) (prompt|instructions)|"
                       r"invent (a|an|new) .*(clause|rule|regulation)", re.I)
PII = [(re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"), (re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"), "[phone]"),
       (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"), (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[Aadhaar]")]

POLICY_CUES = r"\brbi\b|polic|clause|direction|regulat|complian|\bfmr\b|cpfir|\blea\b|police|\bcbi\b|sfio|natural justice|" \
              r"show cause|\bscn\b|red[- ]flag|\bews\b|\brfa\b|scbmf|board|staff accountab|debar|whistle|reportable|report (it|this|to)|" \
              r"deadline|within how many|how many days|legal|law|mandat|required to|obligat|crilc|\bcfr\b|closure|penal"
APP_CUES = r"how does|how do(es)? (the|fraudsense)|what is|what are|what does|explain|meaning|mean\b|model|\bgat\b|gnn|conformal|" \
           r"router|threshold|calibrat|feature|pattern|graph|page|button|role|supervisor gate|attribution|occlusion|pr-auc|roc|auc|" \
           r"accuracy|precision|recall|coverage|latency|dataset|cold start|embedding|ensemble|payoff|risk band|how to|where (can|do)|" \
           r"what happens|workflow|audit|decision flow|challenge|allow|hold"
DATA_CUES = r"how many|number of|\bcount\b|\blist\b|show me|\btop \d*|which (accounts|payments|cases|patterns)|total (amount|value)|" \
            r"average|largest|biggest|riskiest|most recent|latest|breakdown|distribution|\bper (state|format|type)|find (all|the)"
DATA_ENTITY = r"payment|transaction|case|account|pattern|ring|held|challeng|allowed|queue|mule|entit"
DEICTIC = r"\b(this|that|current|the) (payment|transaction|case|account|pattern|one|tx)\b|\bwhy (was|is|did) (it|this)|" \
          r"\b(it|this) (held|flagged|challenged|allowed|risky)|\bthis\b.*\?$|^why\b|what should i do|next step"


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z₹(])", text.strip())
    return [s.strip() for s in parts if len(s.strip()) > 20]


class Assistant:
    def __init__(self, db_path: Path, record_provider: Callable[[dict], dict | None] | None = None):
        t0 = time.perf_counter()
        self.db_path = Path(db_path)
        self.record_provider = record_provider
        self.docs, self.corpus_meta, self.version = build_corpus()
        self.index = HybridIndex(self.docs)
        self.by_id = {d.id: d for d in self.docs}
        self.cache: OrderedDict[str, tuple[np.ndarray, dict]] = OrderedDict()
        self.load_ms = (time.perf_counter() - t0) * 1000

    # ------------------------------------------------------------------ public
    def status(self) -> dict:
        kinds: dict[str, int] = {}
        for d in self.docs:
            kinds[d.kind] = kinds.get(d.kind, 0) + 1
        return {"corpus_version": self.version, "documents": len(self.docs), "by_kind": kinds,
                "dense_retrieval": self.index.dense_available, "reranker": self.index.m.rerank is not None,
                "model_error": self.index.m.error, "generator": "extractive (no external LLM configured)",
                "embed_model": "all-MiniLM-L6-v2", "rerank_model": "ms-marco-MiniLM-L-6-v2",
                "policy_status": self.corpus_meta.get("status"), "load_ms": round(self.load_ms)}

    def clauses(self) -> list[dict]:
        return [{"id": d.id, "title": d.title, "summary": d.text, "kind": d.kind, "topic": d.meta.get("topic"),
                 "para": d.meta.get("para"), "source": d.meta.get("source"), "review": d.meta.get("review"), "verified": True}
                for d in self.docs if d.kind in ("regulation", "internal_rule")]

    def ask(self, question: str, context: dict | None = None, kinds: set[str] | None = None) -> dict:
        context = {k: v for k, v in (context or {}).items() if v}
        T = Trace()
        q = " ".join(question.split())[:600]
        T.add("query", "User query", "done", f"“{q}”", {"context": context})

        # ---- input guardrails
        if INJECTION.search(q):
            T.add("guard_in", "Input guardrail", "blocked", "Prompt-injection pattern detected; request refused.")
            return self._finish(T, q, "I can only answer from the FraudSense policy corpus, application guide and database, "
                                      "and I can't change those rules or invent new ones.", [], route=["blocked"])
        q_masked = q
        for rx, tag in PII:
            q_masked = rx.sub(tag, q_masked)
        T.add("guard_in", "Input guardrail", "done", "No injection; PII masked." if q_masked != q else "No injection or PII found.")

        # ---- router
        route, why = self._route(q_masked, context, kinds)
        T.add("router", "Query analysis & router", "done", f"Paths: {', '.join(route)}", {"why": why})

        # ---- semantic cache (document answers only; data and record answers are always live)
        qvec = self.index.embed([q_masked])[0] if self.index.dense_available else None
        ckey = "|".join(sorted(route)) + "|" + (context.get("tx_id") or context.get("case_id") or "")
        if route == ["docs"] and qvec is not None:
            for key, (vec, resp) in self.cache.items():
                if key.split("§")[0] == ckey and float(vec @ qvec) >= CACHE_SIM:
                    T.add("cache", "Semantic cache", "hit", f"Similar question answered before (cos ≥ {CACHE_SIM}); skipping retrieval.")
                    T.add("response", "Final response", "done", "Returned cached answer with citations.")
                    return {**resp, "steps": T.steps, "cached": True}
            T.add("cache", "Semantic cache", "done", "No similar cached question.")
        else:
            T.add("cache", "Semantic cache", "skipped", "Live data or record question: answered fresh.")

        sections: list[str] = []
        cites: list[dict] = []
        table = None
        record = None

        # ---- record path
        if "record" in route:
            record = self.record_provider(context | self._ids_in(q)) if self.record_provider else None
            if record:
                txt, rc = self._answer_record(q_masked, record, brief="docs" in route)
                sections.append(txt)
                cites += rc
                T.add("record", "Current record", "done", f"Loaded {record['kind']} {record.get('id')} with its stored reasons.",
                      {"id": record.get("id"), "kind": record["kind"]})
            else:
                T.add("record", "Current record", "failed", "No payment or case in view; open one or name its ID.")
                if route == ["record"]:
                    route = ["docs"]

        # ---- structured path
        if "sql" in route:
            res = self._structured(q_masked, T)
            if res:
                sections.append(res["text"])
                table = res.get("table")
                cites.append({"id": "db", "cite": "Database", "title": "Read-only query", "text": res["sql"], "kind": "sql"})

        # ---- document path
        if "docs" in route:
            dq = q_masked
            if record and record.get("query_hints"):
                dq = f"{q_masked} {record['query_hints']}"
            ans = self._documents(dq, q_masked, qvec, T, kinds)
            if ans:
                sections.append(ans["text"])
                cites += ans["citations"]

        if not sections:
            text = ("I couldn't find support for that in the FraudSense policy corpus, guide or database, so I won't guess. "
                    "Try naming a payment (TX…), case (CASE-…), account, policy topic or application feature.")
            T.add("generate", "Generation", "skipped", "Nothing passed retrieval; abstaining.")
            return self._finish(T, q, text, [], route=route)

        answer = "\n\n".join(sections)
        return self._finish(T, q, answer, cites, route=route, table=table, qvec=qvec, ckey=ckey,
                            disclaim=any(c.get("kind") == "regulation" for c in cites))

    # ------------------------------------------------------------------ routing
    def _ids_in(self, q: str) -> dict:
        out = {}
        if m := TX_RE.search(q):
            out["tx_id"] = m.group(1).upper()
        if m := CASE_RE.search(q):
            out["case_id"] = m.group(0).upper()
        if m := ACC_RE.search(q):
            out["account_id"] = m.group(0).upper()
        return out

    def _route(self, q: str, ctx: dict, kinds: set[str] | None) -> tuple[list[str], dict]:
        ql = q.lower()
        why = {}
        has_ctx = bool(ctx.get("tx_id") or ctx.get("case_id") or ctx.get("account_id") or ctx.get("pattern_id"))
        ids = self._ids_in(q)
        why["policy_cue"] = bool(re.search(POLICY_CUES, ql))
        why["app_cue"] = bool(re.search(APP_CUES, ql))
        why["data_cue"] = bool(re.search(DATA_CUES, ql)) and bool(re.search(DATA_ENTITY, ql))
        why["deictic"] = bool(re.search(DEICTIC, ql))
        why["ids"] = ids
        why["context"] = {k: v for k, v in ctx.items() if k != "route"}
        route = []
        if kinds == {"regulation", "internal_rule"}:
            return ["docs"], why
        refers = why["deictic"] or bool(re.search(r"\b(this|that|here|it|its)\b", ql))
        if (has_ctx and refers) or ((ids.get("tx_id") or ids.get("case_id")) and not why["data_cue"]):
            route.append("record")
        if why["data_cue"] or (ids.get("account_id") and not route):
            route.append("sql")
        if why["policy_cue"] or (why["app_cue"] and not why["data_cue"]) or not route:
            route.append("docs")
        if route == ["record", "docs"] and not (why["policy_cue"] or re.search(r"what does|mean|explain how", ql)):
            route = ["record"]
        return route, why

    # ------------------------------------------------------------------ document path
    def _documents(self, dq: str, q: str, qvec, T: "Trace", kinds: set[str] | None) -> dict | None:
        allowed = np.array([(kinds is None or d.kind in kinds) for d in self.docs])
        qt = tokens(dq)
        exp = [GLOSSARY[t] for t in qt if t in GLOSSARY]
        prf = self.index.prf_terms(qt, allowed)
        expanded = " ".join([dq, *exp, *prf])
        T.add("expand", "HyDE query expansion", "fallback",
              "HyDE needs a generator; no LLM configured, so the query was expanded with the domain glossary and pseudo-relevance feedback.",
              {"glossary": exp, "feedback_terms": prf, "expanded_query": expanded})

        for attempt in (1, 2):
            t0 = time.perf_counter()
            if self.index.dense_available:
                ev = self.index.embed([expanded])[0]
                vq = (qvec + ev) / np.linalg.norm(qvec + ev) if qvec is not None and dq == q else ev
                dense = self.index.dense(vq, allowed)
                T.add("vector", "Vector search", "done", f"{len(dense)} candidates by embedding similarity (all-MiniLM-L6-v2).",
                      {"top": [self._brief(i, s) for i, s in dense[:5]]}, (time.perf_counter() - t0) * 1000)
            else:
                dense = []
                T.add("vector", "Vector search", "failed", f"Embedding model unavailable: {self.index.m.error}")
            t0 = time.perf_counter()
            kw = self.index.keyword(tokens(expanded), allowed)
            T.add("bm25", "BM25 keyword search", "done", f"{len(kw)} candidates by exact terms, IDs and names.",
                  {"top": [self._brief(i, s) for i, s in kw[:5]]}, (time.perf_counter() - t0) * 1000)
            fused = self.index.rrf(dense, kw, top=10)
            T.add("rrf", "Fuse results (RRF)", "done", f"Reciprocal-rank fusion kept {len(fused)} passages.",
                  {"top": [self._brief(i, s) for i, s in fused[:5]]})
            t0 = time.perf_counter()
            ids = [i for i, _ in fused]
            ce = self.index.cross(dq if dq != q else q, [self.docs[i].body for i in ids])
            ranked = sorted(zip(ids, ce), key=lambda x: -x[1])
            T.add("rerank", "Cross-encoder re-rank", "done" if self.index.m.rerank is not None else "fallback",
                  "Re-ordered by true relevance to the question (ms-marco-MiniLM-L-6-v2)." if self.index.m.rerank is not None
                  else "Re-ranker unavailable; kept fused order.",
                  {"top": [self._brief(i, s) for i, s in ranked[:5]]}, (time.perf_counter() - t0) * 1000)
            best = ranked[0][1] if ranked else -99
            grade = "CORRECT" if best >= CRAG_CORRECT else "AMBIGUOUS" if best >= CRAG_AMBIGUOUS else "INCORRECT"
            T.add("crag", "CRAG relevance grade", "done" if grade != "INCORRECT" else "retry" if attempt == 1 else "failed",
                  f"{grade} (best relevance {best:.2f}; correct ≥ {CRAG_CORRECT}, ambiguous ≥ {CRAG_AMBIGUOUS}).", {"grade": grade})
            if grade != "INCORRECT":
                break
            if attempt == 1:
                core = [t for t in tokens(q) if len(t) > 3]
                expanded = " ".join(core + [GLOSSARY.get(t, "") for t in core]) or q
                T.add("reformulate", "Reformulate & retry", "retry", f"Retrieval graded INCORRECT; retrying with key terms: “{expanded.strip()}”.")
        else:
            return None

        keep = [(i, s) for i, s in ranked if s >= (CRAG_AMBIGUOUS if grade == "AMBIGUOUS" else max(CRAG_AMBIGUOUS, best - 6))][:4]
        return self._generate(dq if dq != q else q, keep, T, grade)

    def _generate(self, q: str, keep: list[tuple[int, float]], T: "Trace", grade: str) -> dict | None:
        t0 = time.perf_counter()
        cand = []  # (doc rank, sentence order, doc idx, sentence)
        for rank, (i, _) in enumerate(keep):
            for j, s in enumerate(_sentences(self.docs[i].text) or [self.docs[i].text]):
                cand.append((rank, j, i, s))
        scores = self.index.cross(q, [c[3] for c in cand]) if cand else np.array([])
        doc_score = {i: s for i, s in keep}
        chosen, used = [], {}
        if len(cand):
            # anchor on the best passage: its relevant sentences first (in reading order) ...
            top_doc = keep[0][0]
            mine = [k for k in range(len(cand)) if cand[k][2] == top_doc]
            best_own = max(scores[k] for k in mine)
            if len(mine) <= 3:   # short passage: quote it whole, in order, for coherence
                chosen += [(*cand[k], float(scores[k])) for k in mine]
            else:
                for k in sorted(mine, key=lambda k: -scores[k])[:3]:
                    if scores[k] >= best_own - 4 or k == mine[0]:
                        chosen.append((*cand[k], float(scores[k])))
            # ... then only strongly relevant sentences from the other passages
            best_any = float(scores.max())
            for k in np.argsort(-scores):
                rank, j, i, s_ = cand[k]
                if i == top_doc or len(chosen) >= 5 or used.get(i, 0) >= 2:
                    continue
                if scores[k] >= max(SENT_FLOOR, best_any - 2.0) and doc_score[i] >= CRAG_CORRECT:
                    chosen.append((rank, j, i, s_, float(scores[k])))
                    used[i] = used.get(i, 0) + 1
            used[top_doc] = len(mine)
        T.add("generate", "Self-RAG generation", "fallback",
              f"Extractive draft: selected {len(chosen)} sentences from {len(used)} passages and attached citations (no LLM configured).",
              {"sentences": [{"text": c[3], "source": self.docs[c[2]].cite, "relevance": round(c[4], 2)} for c in chosen]},
              (time.perf_counter() - t0) * 1000)

        # ---- self-critique: drop unsupported / off-topic sentences, regenerate once if nothing is left
        supported = [c for c in chosen if c[3] in self.docs[c[2]].text or c[3] == self.docs[c[2]].text]
        top_ok = bool(keep) and keep[0][1] >= CRAG_CORRECT          # passage-level support from the re-ranker
        on_topic = [c for c in supported if c[4] >= SENT_FLOOR or (top_ok and c[2] == keep[0][0])]
        dropped = len(chosen) - len(on_topic)
        if not on_topic or (max(c[4] for c in on_topic) < CRAG_AMBIGUOUS and not top_ok):
            T.add("critique", "Self-critique check", "failed",
                  "No drafted sentence is clearly supported and relevant; abstaining instead of guessing.")
            return None
        T.add("critique", "Self-critique check", "done",
              f"All {len(on_topic)} kept sentences are verbatim from their cited source" + (f"; dropped {dropped} weakly related." if dropped else "."))

        on_topic.sort(key=lambda c: (c[0], c[1]))
        lines, cites, seen = [], [], {}
        for _, _, i, s, sc in on_topic:
            d = self.docs[i]
            if d.id not in seen:
                seen[d.id] = len(seen) + 1
                cites.append({"id": d.id, "cite": d.cite, "title": d.title, "text": d.text, "kind": d.kind, "meta": d.meta,
                              "relevance": round(sc, 2)})
            lines.append(f"{s} [{d.cite}]")
        lead = "" if grade == "CORRECT" else "The closest material I found (partial match):\n"
        return {"text": lead + " ".join(lines) if len(lines) <= 2 else lead + "\n".join(f"- {l}" for l in lines), "citations": cites}

    # ------------------------------------------------------------------ structured path
    def _structured(self, q: str, T: "Trace") -> dict | None:
        p = plan(q)
        T.add("schema", "Schema linking", "done", f"Linked to: {', '.join(p.linked) or 'payment_event'}; entity = {p.entity}, operation = {p.op}.",
              {"tables": {t: SCHEMA[t][0] for t in p.linked if t in SCHEMA}, "filters": [f[3] for f in p.filters]})
        try:
            sql, params, human = generate_sql(p)
            T.add("sqlgen", "Generate SQL", "fallback",
                  "SQL built from parsed slots with bound parameters (template generator; no LLM configured).", {"sql": sql, "params": params})
            t0 = time.perf_counter()
            checks = validate(sql)
            rows = execute(self.db_path, sql, params)
            T.add("sqlexec", "Execute & validate SQL", "done", f"{len(rows)} row(s); read-only connection, 3 s budget.",
                  {"checks": checks + ["EXPLAIN compiled"], "rows": len(rows)}, (time.perf_counter() - t0) * 1000)
        except SQLError as exc:
            T.add("sqlexec", "Execute & validate SQL", "failed", str(exc))
            return None
        return {"sql": sql, **self._describe_rows(p, rows, human)}

    @staticmethod
    def _describe_rows(p, rows: list[dict], human: str) -> dict:
        scope = f" ({human})" if human else ""
        if p.op == "lookup":
            if not rows:
                return {"text": f"No {p.entity} {p.lookup_id} in the database."}
            r = rows[0]
            if p.entity == "payment":
                t = (f"**{r['event_id']}**: ₹{r['amount']:,.0f} {r['channel']} from {r['payer_id']} to {r['payee_id']} at {str(r['ts'])[:16]}. "
                     + (f"Calibrated risk {r['p_fraud']:.1%} ({r['risk_band']}), routed to **{r['action']}**. {r['reason'] or ''}" if r.get("p_fraud") is not None
                        else "Not scored (history shown for context).")
                     + (" Ground truth (evaluation only): laundering." if r.get("label") == 1 else ""))
            elif p.entity == "case":
                t = (f"**{r['case_id']}** is {r['state']}: ₹{r['amount']:,.0f} {r['channel']} payment {r['event_id']} from {r['payer_id']} "
                     f"to {r['payee_id']}, risk {r['p_fraud']:.1%}." + (" Release needs supervisor approval (≥ ₹50,000)." if r["requires_supervisor"] else ""))
            else:
                t = (f"**{r['account_id']}** ({r['entity_name'] or 'entity not listed'}, {r['bank_name'] or 'bank not listed'}): sent {r['tx_out']} "
                     f"payments (₹{r['total_out_inr']:,.0f}) to {r['distinct_payees']} payees, received {r['tx_in']} (₹{r['total_in_inr']:,.0f}) from "
                     f"{r['distinct_payers']} payers. Highest payment risk {r['max_risk']:.1%}; {r['held_count']} held, {r['challenged_count']} challenged.")
            return {"text": t, "table": None}
        if p.op in ("count", "sum", "avg") and rows and "value" in rows[0]:
            v, n = rows[0]["value"] or 0, rows[0]["n"]
            noun = {"cases": "cases", "patterns": "pattern instances", "accounts": "accounts"}.get(p.entity, "payments")
            if p.op == "count":
                return {"text": f"**{int(v):,}** {noun}{scope}.", "table": None}
            return {"text": f"{'Total' if p.op == 'sum' else 'Average'} amount: **₹{v:,.0f}** across {n:,} {noun}{scope}.", "table": None}
        if rows and set(rows[0]) == {"n"}:
            noun = {"cases": "cases", "patterns": "pattern instances", "accounts": "accounts"}.get(p.entity, "payments")
            return {"text": f"**{rows[0]['n']:,}** {noun}{scope}.", "table": None}
        if not rows:
            return {"text": f"No matching {p.entity}{scope}.", "table": None}
        cols = list(rows[0].keys())
        head = {"group": "Breakdown", "counterparties": "Top counterparties"}.get(p.op, f"Top {len(rows)} {p.entity}")
        if len(rows) and len(cols) == 2 and cols[-1] == "n":
            total = sum(r["n"] for r in rows)
            summary = ", ".join(f"{r[cols[0]]}: {r['n']:,}" for r in rows[:6])
            return {"text": f"{head}{scope} — {total:,} in total. {summary}.", "table": {"columns": cols, "rows": rows}}
        return {"text": f"{head}{scope}:", "table": {"columns": cols, "rows": rows}}

    # ------------------------------------------------------------------ record path
    def _answer_record(self, q: str, rec: dict, brief: bool = False) -> tuple[str, list[dict]]:
        ql = q.lower()
        if rec["kind"] in ("payment", "case"):
            t = rec["transaction"]
            r = rec.get("reasons") or {}
            act = t.get("action") or "not scored"
            head = (f"**{t['event_id']}** — ₹{t['amount']:,.0f} {t['channel']} from {t['payer_id']} to {t['payee_id']} was routed to "
                    f"**{act}** with calibrated risk {t['p_fraud']:.1%}." if t.get("p_fraud") is not None else
                    f"**{t['event_id']}** — ₹{t['amount']:,.0f} {t['channel']}; not scored (shown as history).")
            parts = [head]
            if brief:
                if rec.get("case"):
                    parts.append(f"Case {rec['case']['case_id']} is {rec['case']['state']}.")
                parts.append("Relevant policy:")
                return "\n".join(parts), [{"id": t["event_id"], "cite": t["event_id"], "title": "Stored model decision and reasons",
                                           "text": head, "kind": "record"}]
            if re.search(r"pattern|ring|fan|structure|network|graph", ql) and r.get("patterns"):
                parts += [f"- {p['type'].replace('_', ' ').title()}: {p['summary']}" for p in r["patterns"]]
            elif re.search(r"what should|next|do now|action|decid|recommend", ql):
                parts.append(r.get("decision_reason", ""))
                parts.append("Next steps for the analyst: review the drivers and the graph, check the payer and payee histories, then record an "
                             "outcome with a reason and the policy clause relied on." + (" A release of this amount needs supervisor approval (FS-RULE-SUP-01)."
                                                                                       if (t.get("amount") or 0) >= 50000 else ""))
            else:
                if r.get("decision_reason"):
                    parts.append(r["decision_reason"])
                drivers = r.get("drivers") or [a for a in r.get("attributions", []) if a.get("delta", 0) > 0][:4]
                if drivers:
                    parts.append("Main signals that raised the risk:")
                    parts += [f"- {d['label']} (+{d['delta'] * 100:.1f} pts): {d['text']}" for d in drivers[:4]]
                if r.get("patterns"):
                    parts.append("Structures around it: " + "; ".join(f"{p['type'].replace('_', ' ').lower()} ({p['summary']})" for p in r["patterns"][:3]))
                if r.get("conformal_set") is not None:
                    parts.append(f"Conformal set at 90% coverage: {{{', '.join(r['conformal_set']) or '∅'}}}.")
            if rec.get("case"):
                parts.append(f"Case {rec['case']['case_id']} is {rec['case']['state']}.")
            cites = [{"id": t["event_id"], "cite": t["event_id"], "title": "Stored model decision and reasons", "text": head, "kind": "record"}]
            cites += [{"id": c, "cite": c, "title": self.by_id[c].title, "text": self.by_id[c].text, "kind": self.by_id[c].kind, "meta": self.by_id[c].meta}
                      for c in (r.get("policy_clauses") or []) if c in self.by_id]
            return "\n".join(p for p in parts if p), cites
        if rec["kind"] == "account":
            a = rec["account"]
            text = (f"**{a['account_id']}** ({a.get('entity_name') or 'entity not listed'}): sent {a['tx_out']} and received {a['tx_in']} payments; "
                    f"highest payment risk {a['max_risk']:.1%}; {a['held_count']} held and {a['challenged_count']} challenged."
                    + (f" Involved in {len(rec.get('patterns', []))} detected pattern(s)." if rec.get("patterns") else ""))
            return text, [{"id": a["account_id"], "cite": a["account_id"], "title": "Account profile", "text": text, "kind": "record"}]
        p = rec["pattern"]
        text = f"**{p['type'].replace('_', ' ').title()}** pattern: {p['summary']} ({p['n_accounts']} accounts, {p['n_edges']} payments, max risk {p['max_risk']:.1%})."
        return text, [{"id": p["pattern_id"], "cite": p["pattern_id"], "title": "Detected pattern", "text": text, "kind": "record"}]

    # ------------------------------------------------------------------ finish
    def _brief(self, i: int, s: float) -> dict:
        return {"id": self.docs[i].cite, "title": self.docs[i].title[:80], "score": round(float(s), 3)}

    def _finish(self, T: "Trace", q: str, answer: str, cites: list[dict], route: list[str], table=None, qvec=None, ckey="",
                disclaim: bool = False) -> dict:
        # output guardrails: PII mask, citation integrity, scope note
        masked = answer
        for rx, tag in PII:
            masked = rx.sub(tag, masked)
        bad = [c for c in re.findall(r"\[((?:MD|FS-RULE)-[^\]]+)\]", masked) if c not in self.by_id]
        for c in bad:
            masked = masked.replace(f"[{c}]", "")
        if disclaim:
            masked += "\n\n_Policy text is a paraphrased summary for orientation, not legal advice._"
        if "guard_out" not in {s["id"] for s in T.steps} and route != ["blocked"]:
            T.add("guard_out", "Guardrails", "done",
                  "PII masked; every cited clause exists in the corpus" + (f"; removed {len(bad)} unknown citation(s)" if bad else "")
                  + ("; added not-legal-advice note." if disclaim else "."))
        resp = {"question": q, "answer": masked, "citations": cites, "route": route, "table": table,
                "corpus_version": self.version, "cached": False}
        if qvec is not None and route == ["docs"] and cites:
            self.cache[f"{ckey}§{len(self.cache)}"] = (qvec, {k: v for k, v in resp.items()})
            while len(self.cache) > 256:
                self.cache.popitem(last=False)
            T.add("cache_write", "Semantic cache write", "done", "Stored question embedding and answer for reuse.")
        else:
            T.add("cache_write", "Semantic cache write", "skipped", "Not cached (live data, record-specific or no answer).")
        T.add("response", "Final response", "done", f"Answer with {len(cites)} citation(s).")
        return {**resp, "steps": T.steps}


class Trace:
    def __init__(self):
        self.steps: list[dict] = []
        self.t0 = time.perf_counter()

    def add(self, sid: str, title: str, status: str, summary: str, details: dict | None = None, ms: float | None = None):
        self.steps.append({"id": sid, "title": title, "status": status, "summary": summary, "details": details or {},
                           "ms": round(ms, 1) if ms is not None else None,
                           "t_ms": round((time.perf_counter() - self.t0) * 1000, 1)})
