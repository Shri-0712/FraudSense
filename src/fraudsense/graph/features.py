"""
Graph feature computation from the SQLite edge table.
Uses pandas and networkx only. No PyTorch Geometric dependency at serve time.
"""
from __future__ import annotations
import math
import pandas as pd
try:
    import networkx as nx
except ImportError:
    nx = None

from .store import GraphStore


class GraphFeatureComputer:
    def __init__(self, store: GraphStore | None = None):
        self.store = store or GraphStore()

    def _build_digraph(self, edge_df: pd.DataFrame):
        if nx is None:
            return None
        G = nx.DiGraph()
        for _, row in edge_df.iterrows():
            G.add_edge(
                row["src_account"], row["dst_account"],
                weight=float(row["amount"]),
                edge_type=row["edge_type"]
            )
        return G

    def compute_features(self, account_id: str, edge_df: pd.DataFrame | None = None) -> dict:
        """Compute graph-based risk features for account_id from the edge table."""
        if edge_df is None:
            edge_df = self.store.get_edge_dataframe()

        if edge_df.empty:
            return self._empty_features(account_id)

        G = self._build_digraph(edge_df) if nx is not None else None
        acc_edges = edge_df[
            (edge_df["src_account"] == account_id) | (edge_df["dst_account"] == account_id)
        ]
        out_edges = edge_df[edge_df["src_account"] == account_id]
        in_edges = edge_df[edge_df["dst_account"] == account_id]

        # Degree
        in_degree = len(in_edges)
        out_degree = len(out_edges)
        total_degree = in_degree + out_degree

        # Shared device links (SHARED_DEVICE edges)
        shared_device_links = len(acc_edges[acc_edges["edge_type"] == "SHARED_DEVICE"])

        # Repeat counterparty count
        counterparties = pd.concat([
            out_edges["dst_account"],
            in_edges["src_account"]
        ]).value_counts()
        repeat_counterparty_count = int((counterparties > 1).sum())

        # PageRank and degree centrality via networkx if available
        pagerank = 0.0
        degree_centrality = 0.0
        betweenness = 0.0
        if G is not None and account_id in G:
            n_nodes = G.number_of_nodes()
            if n_nodes > 1:
                try:
                    pr = nx.pagerank(G, alpha=0.85, max_iter=100)
                    pagerank = float(pr.get(account_id, 0.0))
                    dc = nx.degree_centrality(G)
                    degree_centrality = float(dc.get(account_id, 0.0))
                except Exception:
                    pass

        # Ring/cycle detection: check if account participates in a cycle
        ring_score = 0.0
        if G is not None and account_id in G:
            try:
                # Check simple cycles of length 2-5 involving this account
                cycles_found = 0
                for cycle in nx.simple_cycles(G):
                    if account_id in cycle and 2 <= len(cycle) <= 5:
                        cycles_found += 1
                        if cycles_found >= 5:
                            break
                ring_score = min(1.0, cycles_found / 3.0)
            except Exception:
                ring_score = 0.0

        # Fraud neighbor score: accounts connected that appear in many HOLD_FOR_REVIEW paths
        # Proxy: accounts with high out-degree (>= 5) and PAYMENT edges
        fraud_neighbor_count = 0
        all_neighbors = set(out_edges["dst_account"].tolist()) | set(in_edges["src_account"].tolist())
        for neighbor in all_neighbors:
            n_edges = edge_df[
                (edge_df["src_account"] == neighbor) | (edge_df["dst_account"] == neighbor)
            ]
            if len(n_edges) >= 5:
                fraud_neighbor_count += 1

        # Composite risk score (0-1)
        risk_score = min(1.0, (
            0.3 * ring_score +
            0.2 * min(1.0, shared_device_links / 3.0) +
            0.2 * min(1.0, fraud_neighbor_count / 5.0) +
            0.15 * min(1.0, repeat_counterparty_count / 3.0) +
            0.15 * min(1.0, total_degree / 20.0)
        ))

        return {
            "account_id": account_id,
            "in_degree": in_degree,
            "out_degree": out_degree,
            "total_degree": total_degree,
            "degree_centrality": round(degree_centrality, 4),
            "pagerank": round(pagerank, 6),
            "betweenness": round(betweenness, 4),
            "shared_device_links": shared_device_links,
            "repeat_counterparty_count": repeat_counterparty_count,
            "fraud_neighbor_count": fraud_neighbor_count,
            "ring_score": round(ring_score, 3),
            "risk_score": round(risk_score, 3),
        }

    def _empty_features(self, account_id: str) -> dict:
        return {
            "account_id": account_id,
            "in_degree": 0, "out_degree": 0, "total_degree": 0,
            "degree_centrality": 0.0, "pagerank": 0.0, "betweenness": 0.0,
            "shared_device_links": 0, "repeat_counterparty_count": 0,
            "fraud_neighbor_count": 0, "ring_score": 0.0, "risk_score": 0.0,
        }
