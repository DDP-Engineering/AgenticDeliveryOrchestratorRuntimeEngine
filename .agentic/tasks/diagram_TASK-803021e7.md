# Worker and conductor boundaries

```mermaid
flowchart LR
  Worker -->|due or command| Inventory --> Conductor
  Conductor --> Replies --> Pi
  Conductor --> Measurement --> Candidate
  Journal --> Summary
  classDef changed fill:#faeeda,stroke:#854f0b
  class Worker,Replies,Measurement,Summary changed
```

```mermaid
sequenceDiagram
  Forge->>Conductor: Answered
  Conductor->>Store: Persist bounded batch
  Conductor->>Pi: Deliver quoted discussion
  Pi-->>Conductor: Success or question
  Conductor->>Store: Advance cursor
```

```mermaid
stateDiagram-v2
  Parked --> Parked: Oversized
  Parked --> Pending: Saved batch
  Pending --> Pending: Retry
  Pending --> Delivered: Response
  Delivered --> Parked: New question
```
