"""
FraudSense assistant: a routed RAG pipeline over policy, application documentation, the case
database and the payment being viewed.

Modules follow the planned flow (router -> document path with query expansion, hybrid
retrieval, RRF fusion, cross-encoder re-ranking and CRAG grading / structured Text-to-SQL path
-> generation -> self-critique -> guardrails -> semantic cache). Every answer carries a
step-by-step trace of what each module did.
"""
from .pipeline import Assistant

__all__ = ["Assistant"]
