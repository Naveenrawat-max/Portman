# Code graph

Generated with [graphify](https://pypi.org/project/graphifyy/) (`graphify update .`, no LLM) over `portman/`, `Portfolio/`, `templates/` and `docs/`.

- `graph.html`: interactive graph. Open it in a browser. Nodes are files, classes and functions; edges are `imports`, `calls`, `inherits`, `contains` and `method`.
- `graph.json`: the same graph for tools. Query it with `graphify callers NAME`, `graphify callees NAME`, `graphify chain A B`, `graphify importers FILE`, `graphify god-nodes --graph docs/graph/graph.json`.
- `GRAPH_REPORT.md`: hubs, communities and surprising links.

Rebuild after changes: copy the source folders to a scratch directory and run `graphify update .` there, then copy `graphify-out/{graph.html,graph.json,GRAPH_REPORT.md}` back here.
