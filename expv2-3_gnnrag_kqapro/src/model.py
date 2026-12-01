"""Lean relation-aware GNN reasoner — simplified stand-in for GNN-RAG's own
ReaRev retriever (Mavromatis & Karypis 2022), not a literal reimplementation.

ReaRev does multi-round, question-conditioned message passing with GRU-based
node updates and an attention-gated relation selection per round; we keep the
same *shape* (entity/relation embeddings -> L rounds of relational message
passing -> GRU update -> per-node answer score) but drop round-level
re-attention and instruction decoding, since the point of this script is to
get a real, GPU-timed forward/backward pass for a training-time estimate,
not to reproduce ReaRev's reported numbers.

Works on one example (one question + its retrieved subgraph) at a time —
batch size 1 — since subgraphs have wildly different sizes; a production
version would pad/batch by subgraph size bucket, which is deliberately
out of scope for the mini-job time estimate.
"""
from __future__ import annotations

import torch
import torch.nn as nn


class GNNReasoner(nn.Module):
    def __init__(
        self,
        num_entities: int,
        num_relations: int,
        vocab_size: int = 8000,
        hidden_dim: int = 128,
        num_layers: int = 3,
    ):
        super().__init__()
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.vocab_size = vocab_size

        self.entity_emb = nn.Embedding(num_entities, hidden_dim)
        self.relation_emb = nn.Embedding(num_relations, hidden_dim)
        self.word_emb = nn.Embedding(vocab_size, hidden_dim)
        self.question_proj = nn.Linear(hidden_dim, hidden_dim)

        self.msg_proj = nn.Linear(hidden_dim * 2, hidden_dim)
        self.update_cell = nn.GRUCell(hidden_dim, hidden_dim)
        self.scorer = nn.Linear(hidden_dim * 2, 1)

    def encode_question(self, word_ids: torch.Tensor) -> torch.Tensor:
        """word_ids: (n_words,) -> (hidden_dim,) via mean pooling + linear."""
        emb = self.word_emb(word_ids).mean(dim=0)
        return torch.relu(self.question_proj(emb))

    def forward(
        self,
        entity_idx: torch.Tensor,   # (n_nodes,) global entity vocab ids
        edge_src: torch.Tensor,     # (n_edges,) local node index
        edge_dst: torch.Tensor,     # (n_edges,) local node index
        edge_rel: torch.Tensor,     # (n_edges,) global relation vocab ids
        word_ids: torch.Tensor,     # (n_words,) question tokens
    ) -> torch.Tensor:
        n_nodes = entity_idx.size(0)
        q = self.encode_question(word_ids)  # (hidden_dim,)

        h = self.entity_emb(entity_idx)  # (n_nodes, hidden_dim)
        rel_vecs = self.relation_emb(edge_rel)  # (n_edges, hidden_dim)

        for _ in range(self.num_layers):
            src_h = h[edge_src]  # (n_edges, hidden_dim)
            messages = torch.relu(self.msg_proj(torch.cat([src_h, rel_vecs], dim=-1)))
            agg = torch.zeros(n_nodes, self.hidden_dim, device=h.device, dtype=h.dtype)
            agg.index_add_(0, edge_dst, messages)
            counts = torch.zeros(n_nodes, device=h.device, dtype=h.dtype)
            counts.index_add_(0, edge_dst, torch.ones(edge_dst.size(0), device=h.device, dtype=h.dtype))
            agg = agg / counts.clamp(min=1).unsqueeze(-1)
            h = self.update_cell(agg, h)

        q_expanded = q.unsqueeze(0).expand(n_nodes, -1)
        scores = self.scorer(torch.cat([h, q_expanded], dim=-1)).squeeze(-1)  # (n_nodes,)
        return scores
