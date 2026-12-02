"""
SQLite-backed graph edge store for FraudSense.
All graph edges are persisted here. Feature computation and PyG conversion
read from this store — they do NOT hold the graph in memory during serving.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))

import pandas as pd
from datetime import datetime, UTC
from sqlalchemy import text
from ..audit.log import DatabaseManager, GraphEdgeRecord

class GraphStore:
    def __init__(self, db_manager: DatabaseManager | None = None):
        self.db = db_manager or DatabaseManager()

    def add_edge(self, src_account: str, dst_account: str, ts: datetime,
                 amount: float, event_id: str, edge_type: str, dataset: str) -> int:
        """Insert a directed edge. Returns edge_id."""
        session = self.db.get_session()
        try:
            rec = GraphEdgeRecord(
                src_account=src_account, dst_account=dst_account,
                ts=ts, amount=amount, event_id=event_id,
                edge_type=edge_type, dataset=dataset
            )
            session.add(rec)
            session.commit()
            return rec.edge_id
        finally:
            session.close()

    def get_ego_graph(self, account_id: str, max_hops: int = 2, limit: int = 200) -> dict:
        """Returns ego graph dict {nodes: [...], edges: [...]} centred on account_id."""
        session = self.db.get_session()
        try:
            # Get direct edges (1-hop)
            rows = session.execute(text(
                "SELECT src_account, dst_account, amount, edge_type, dataset, ts "
                "FROM graph_edge WHERE src_account=:aid OR dst_account=:aid "
                "ORDER BY ts DESC LIMIT :lim"
            ), {"aid": account_id, "lim": limit}).mappings().all()
            edges = [dict(r) for r in rows]
            # 2-hop neighbours
            neighbors = set()
            for e in edges:
                neighbors.add(e["src_account"])
                neighbors.add(e["dst_account"])
            if max_hops >= 2:
                for n in list(neighbors - {account_id}):
                    rows2 = session.execute(text(
                        "SELECT src_account, dst_account, amount, edge_type, dataset, ts "
                        "FROM graph_edge WHERE src_account=:aid OR dst_account=:aid "
                        "ORDER BY ts DESC LIMIT 20"
                    ), {"aid": n}).mappings().all()
                    edges.extend([dict(r) for r in rows2])
            # Deduplicate
            seen = set()
            unique_edges = []
            for e in edges:
                key = (e["src_account"], e["dst_account"])
                if key not in seen:
                    seen.add(key)
                    unique_edges.append(e)
            all_accounts = set()
            for e in unique_edges:
                all_accounts.add(e["src_account"])
                all_accounts.add(e["dst_account"])
            nodes = [{"id": acc, "is_center": acc == account_id} for acc in all_accounts]
            return {"nodes": nodes, "edges": unique_edges[:limit]}
        finally:
            session.close()

    def get_all_edges(self, limit: int = 500) -> list[dict]:
        """Returns sampled list of edges for full graph view."""
        session = self.db.get_session()
        try:
            rows = session.execute(text(
                "SELECT src_account, dst_account, amount, edge_type, dataset, ts "
                "FROM graph_edge ORDER BY ts DESC LIMIT :lim"
            ), {"lim": limit}).mappings().all()
            return [dict(r) for r in rows]
        finally:
            session.close()

    def get_edge_dataframe(self) -> pd.DataFrame:
        """Returns all edges as pandas DataFrame for networkx feature computation."""
        session = self.db.get_session()
        try:
            rows = session.execute(text(
                "SELECT src_account, dst_account, amount, edge_type, dataset, ts, event_id "
                "FROM graph_edge ORDER BY ts ASC"
            )).fetchall()
            cols = ["src_account", "dst_account", "amount", "edge_type", "dataset", "ts", "event_id"]
            return pd.DataFrame(rows, columns=cols)
        finally:
            session.close()

    def get_account_edge_count(self, account_id: str) -> dict:
        """Returns {in_degree, out_degree, total} for an account."""
        session = self.db.get_session()
        try:
            out = session.execute(text(
                "SELECT COUNT(*) FROM graph_edge WHERE src_account=:aid"
            ), {"aid": account_id}).scalar()
            inn = session.execute(text(
                "SELECT COUNT(*) FROM graph_edge WHERE dst_account=:aid"
            ), {"aid": account_id}).scalar()
            return {"in_degree": inn or 0, "out_degree": out or 0, "total": (inn or 0) + (out or 0)}
        finally:
            session.close()

    def get_edge_count(self) -> int:
        session = self.db.get_session()
        try:
            return session.execute(text("SELECT COUNT(*) FROM graph_edge")).scalar() or 0
        finally:
            session.close()
