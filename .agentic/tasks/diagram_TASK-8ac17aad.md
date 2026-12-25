# TASK-8ac17aad diagrams

Illustrates `## Design` in `TASK-8ac17aad.md`. The Design text is authoritative.

Added: build, label. Changed: app, about, page. Unchanged: manifest location, store.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    app["web/app.py create_app"]:::changed ==> build["build_info.read_build"]:::added
    build ==> manifest[("package manifest.json")]
    app --> about["GET /api/v1/about"]:::changed
    about ==> store["WebStore.session_user"]
    page["App.tsx About"]:::changed --> about
    page ==> label["buildInfo.ts buildLabel"]:::added
```

## Sequence

Not drawn: one request and one answer, with no asynchronous work.

## State

Not drawn: the change adds no lifecycle.
