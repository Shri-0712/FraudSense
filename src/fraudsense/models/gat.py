"""
GAT (Graph Attention Network) model for FraudSense.
PyTorch Geometric Data objects are constructed ONLY here, at training time.
The serving path (api_server.py, graph/store.py, graph/features.py) is PyG-free.

Decision: See docs/DECISIONS.md#graph-storage-and-pyg-boundary
"""
from __future__ import annotations
import math
from typing import Any
import pandas as pd
import torch
import torch.nn.functional as F
from torch import nn

try:
    from torch_geometric.data import Data
    from torch_geometric.nn import GATConv
    from torch_geometric.loader import NeighborLoader
    _HAS_PYG = True
except ImportError:
    _HAS_PYG = False
    Data = None
    GATConv = None
    NeighborLoader = None


def build_pyg_data(edge_df: pd.DataFrame, node_features_df: pd.DataFrame | None = None):
    """
    Converts the SQLite edge table (as a pandas DataFrame) into a PyG Data object.
    Called ONLY during model training — never at serve time.

    Args:
        edge_df: DataFrame with columns [src_account, dst_account, amount, edge_type, ...]
        node_features_df: Optional DataFrame indexed by account_id with feature columns.
                          If None, degree-based features are auto-computed.

    Returns:
        torch_geometric.data.Data object with:
            - x: node feature matrix (N, F)
            - edge_index: (2, E) COO format
            - edge_attr: (E, 1) edge amounts (log-scaled)
    """
    if not _HAS_PYG:
        raise ImportError("torch_geometric is required for GAT training. Install it with: pip install torch-geometric")

    # Build node index
    all_accounts = sorted(set(edge_df["src_account"].tolist()) | set(edge_df["dst_account"].tolist()))
    account_to_idx = {a: i for i, a in enumerate(all_accounts)}
    N = len(all_accounts)

    # Build edge_index
    src_idx = [account_to_idx[a] for a in edge_df["src_account"]]
    dst_idx = [account_to_idx[a] for a in edge_df["dst_account"]]
    edge_index = torch.tensor([src_idx, dst_idx], dtype=torch.long)

    # Edge attributes: log-scaled amount
    amounts = torch.tensor(
        [[float(a)] for a in edge_df["amount"]],
        dtype=torch.float32
    )
    edge_attr = torch.log1p(amounts)

    # Node features
    if node_features_df is not None:
        x = torch.tensor(
            node_features_df.loc[all_accounts].values,
            dtype=torch.float32
        )
    else:
        # Fallback: degree features only
        in_deg = edge_df.groupby("dst_account").size().to_dict()
        out_deg = edge_df.groupby("src_account").size().to_dict()
        feats = []
        for acc in all_accounts:
            feats.append([
                float(out_deg.get(acc, 0)),
                float(in_deg.get(acc, 0)),
                float(out_deg.get(acc, 0) + in_deg.get(acc, 0)),
            ])
        x = torch.tensor(feats, dtype=torch.float32)

    return Data(x=x, edge_index=edge_index, edge_attr=edge_attr)


if _HAS_PYG:
    class FraudGAT(nn.Module):
        """
        2-layer, 4-head Graph Attention Network for fraud node classification.
        Input dim: flexible (matches node_features_df column count or 3 for degree fallback).
        Output dim: 3 (ALLOW / CHALLENGE / HOLD_FOR_REVIEW probability logits).
        """

        def __init__(self, in_channels: int = 3, hidden_channels: int = 64, out_channels: int = 3, heads: int = 4):
            super().__init__()
            self.conv1 = GATConv(in_channels, hidden_channels, heads=heads, dropout=0.2, concat=True)
            self.conv2 = GATConv(hidden_channels * heads, out_channels, heads=1, dropout=0.2, concat=False)

        def forward(self, data):
            if hasattr(data, "x") and hasattr(data, "edge_index"):
                x, edge_index = data.x, data.edge_index
            else:
                x = data
                edge_index = kwargs.get("edge_index")
            x = self.conv1(x, edge_index)
            x = F.elu(x)
            x = F.dropout(x, p=0.2, training=self.training)
            x = self.conv2(x, edge_index)
            return F.log_softmax(x, dim=1)

    class GATEncoder(nn.Module):
        """
        2-layer Graph Attention Network with multi-head attention for embedding generation.
        """

        def __init__(
            self,
            in_channels: int = 4,
            hidden_channels: int = 16,
            out_channels: int = 64,
            heads: int = 4,
            dropout: float = 0.1,
            config: dict[str, Any] | None = None,
        ):
            super().__init__()
            self.embedding_dim = out_channels
            self.heads = heads
            self.dropout = dropout

            self.conv1 = GATConv(
                in_channels=in_channels,
                out_channels=hidden_channels,
                heads=self.heads,
                dropout=self.dropout,
            )
            self.conv2 = GATConv(
                in_channels=hidden_channels * self.heads,
                out_channels=hidden_channels,
                heads=self.heads,
                dropout=self.dropout,
            )
            self.out_proj = nn.Linear(hidden_channels * self.heads, self.embedding_dim)

        def forward(
            self,
            x: torch.Tensor,
            edge_index: torch.Tensor,
            edge_weight: torch.Tensor | None = None,
        ) -> torch.Tensor:
            h = self.conv1(x, edge_index)
            h = F.elu(h)
            h = F.dropout(h, p=self.dropout, training=self.training)
            h = self.conv2(h, edge_index)
            h = F.elu(h)
            return self.out_proj(h)

        def get_account_embedding(
            self,
            pyg_data: Data,
            payer_idx: int,
            payee_idx: int | None = None,
        ) -> torch.Tensor:
            self.eval()
            with torch.no_grad():
                node_embeds = self.forward(
                    pyg_data.x,
                    pyg_data.edge_index,
                    pyg_data.edge_weight if hasattr(pyg_data, "edge_weight") else None,
                )
                if payer_idx >= len(node_embeds):
                    return torch.zeros(self.embedding_dim, dtype=torch.float)
                payer_emb = node_embeds[payer_idx]
                if payee_idx is not None and payee_idx < len(node_embeds):
                    payee_emb = node_embeds[payee_idx]
                    return (payer_emb + payee_emb) / 2.0
                return payer_emb

        def fit_unsupervised(
            self,
            pyg_data: Data,
            epochs: int = 5,
            lr: float = 0.01,
            batch_size: int = 512,
        ) -> "GATEncoder":
            if pyg_data.num_nodes == 0 or pyg_data.edge_index.shape[1] == 0 or NeighborLoader is None:
                return self
            optimizer = torch.optim.Adam(self.parameters(), lr=lr, weight_decay=1e-4)
            loader = NeighborLoader(
                pyg_data,
                num_neighbors=[10, 5],
                batch_size=batch_size,
                input_nodes=None,
                shuffle=True,
            )
            self.train()
            for _ in range(epochs):
                for batch in loader:
                    optimizer.zero_grad()
                    z = self.forward(batch.x, batch.edge_index)
                    if batch.edge_index.shape[1] > 0:
                        src, dst = batch.edge_index[0], batch.edge_index[1]
                        valid_mask = (src < len(z)) & (dst < len(z))
                        if valid_mask.sum() > 0:
                            s_idx = src[valid_mask]
                            d_idx = dst[valid_mask]
                            pos_scores = (z[s_idx] * z[d_idx]).sum(dim=1)
                            neg_dst = torch.randint(0, len(z), (len(s_idx),), device=z.device)
                            neg_scores = (z[s_idx] * z[neg_dst]).sum(dim=1)
                            loss = (
                                -torch.log(torch.sigmoid(pos_scores) + 1e-8).mean()
                                - torch.log(1.0 - torch.sigmoid(neg_scores) + 1e-8).mean()
                            )
                            loss.backward()
                            optimizer.step()
            self.eval()
            return self

else:
    class FraudGAT:
        """Stub when torch_geometric is not installed."""
        def __init__(self, *args, **kwargs):
            raise ImportError("torch_geometric is required for FraudGAT. Install it with: pip install torch-geometric")

    class GATEncoder:
        """Stub when torch_geometric is not installed."""
        def __init__(self, *args, **kwargs):
            raise ImportError("torch_geometric is required for GATEncoder. Install it with: pip install torch-geometric")
