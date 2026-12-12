# Scoped job consumption

```mermaid
flowchart LR
  Jobs --> Batch --> API
  API --> ExactRuns --> Report
  API --> Summaries --> Report
  classDef changed fill:#faeeda,stroke:#854f0b
  class Batch,API,Summaries changed
```

```mermaid
sequenceDiagram
  Jobs->>API: Authorized project and visible run IDs
  API->>Runtime: Validate selected journals
  API->>Metrics: Read matching summary rows
  API-->>Jobs: Scoped usage with role restrictions
```

```mermaid
stateDiagram-v2
  Empty --> Loading: Visible selection
  Loading --> Ready: Matching rows
  Loading --> Failed: Invalid batch
  Ready --> Loading: Selection changes
  Failed --> Loading: Refresh
```
