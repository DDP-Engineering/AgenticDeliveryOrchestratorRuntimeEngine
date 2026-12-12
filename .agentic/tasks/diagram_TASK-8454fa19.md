# TASK-8454fa19 diagrams

Illustrates Design in TASK-8454fa19.md. The Design text is authoritative.

## Structure

Changed nodes are Web, API, Supervisor, Store and Conductor. Pi is reused.

```mermaid
flowchart LR
    classDef changed fill:#faeeda,stroke:#854f0b
    Web --> API --> Store
    Supervisor --> Store
    Conductor --> Store
    Conductor --> Pi
    class Web,API,Store,Supervisor,Conductor changed
```

## Sequence

```mermaid
sequenceDiagram
    Web->>API: Read overview
    API->>Store: Read authorized inventory
    Store-->>API: Verified rows
    API-->>Web: Attention and active jobs
```

## State

```mermaid
stateDiagram-v2
    working --> awaitingApproval: last allowed validation succeeds
    working --> failed: another launch required beyond budget
    parked --> working: answers and confirmation
```
