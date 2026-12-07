"""Knowledge graph built from document insights: documents, the entities they mention, and
entities linked when they appear in the same documents."""

import json
from collections import defaultdict
from itertools import combinations

from sqlalchemy.orm import Session

from . import models

GRAPH_TYPES = {"person", "organization", "location", "product", "amount", "identifier"}
MAX_NODES = 300


def _entities(insight: models.DocumentInsight) -> list[dict]:
    try:
        items = json.loads(insight.entities_json or "[]")
    except ValueError:
        return []
    return [e for e in items if isinstance(e, dict) and e.get("name") and e.get("type") in GRAPH_TYPES]


def build(db: Session) -> dict:
    docs = {d.id: d.filename for d in db.query(models.Document).all()}
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    seen_in: dict[str, set[int]] = defaultdict(set)
    insights = db.query(models.DocumentInsight).filter(models.DocumentInsight.status == "completed").all()
    for insight in insights:
        if insight.document_id not in docs:
            continue
        doc_node = f"doc:{insight.document_id}"
        nodes[doc_node] = {"id": doc_node, "label": docs[insight.document_id], "type": "document"}
        for entity in _entities(insight):
            key = f"{entity['type']}:{entity['name'].strip().lower()}"
            nodes.setdefault(key, {"id": key, "label": entity["name"].strip(), "type": entity["type"]})
            if insight.document_id not in seen_in[key]:
                seen_in[key].add(insight.document_id)
                edges.append({"source": doc_node, "target": key, "relation": "mentions"})
        if len(nodes) > MAX_NODES:
            break
    by_doc: dict[int, list[str]] = defaultdict(list)
    for key, doc_ids in seen_in.items():
        for doc_id in doc_ids:
            by_doc[doc_id].append(key)
    pair_weight: dict[tuple[str, str], int] = defaultdict(int)
    for keys in by_doc.values():
        for a, b in combinations(sorted(keys)[:40], 2):
            pair_weight[(a, b)] += 1
    edges += [{"source": a, "target": b, "relation": "co_occurs", "weight": w}
              for (a, b), w in pair_weight.items() if w >= 2]
    return {"nodes": list(nodes.values()), "edges": edges,
            "stats": {"documents": sum(1 for n in nodes.values() if n["type"] == "document"),
                      "entities": sum(1 for n in nodes.values() if n["type"] != "document"),
                      "edges": len(edges)}}


def lookup(query: str, db: Session) -> str:
    """Entities whose name contains the query, with the documents mentioning them."""
    graph = build(db)
    q = query.strip().lower()
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    lines = []
    for node in graph["nodes"]:
        if node["type"] != "document" and q and q in node["label"].lower():
            in_docs = [labels[e["source"]] for e in graph["edges"]
                       if e["relation"] == "mentions" and e["target"] == node["id"]]
            lines.append(f"{node['label']} ({node['type']}): mentioned in {', '.join(in_docs)}")
    return "\n".join(lines[:20]) or f"No entity matching '{query}' in the knowledge graph."
