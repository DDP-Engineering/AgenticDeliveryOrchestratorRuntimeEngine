# TASK-1a569340 diagrams

Illustrates `## Design` in `TASK-1a569340.md`. The Design text is authoritative.

Added: route, findings, records. Changed: conductor, retry, texts, verification, question.
Unchanged: journal, session, evidence store.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    conductor["orchestrator _conduct_task_impl"]:::changed ==> verification["verification.py"]:::changed
    retry["orchestrator retry"]:::changed ==> conductor
    verification ==> question["verification/question.md"]:::changed
    verification ==> records["verification/task-records.md"]:::added
    conductor ==> session["_launch_verifier"]
    conductor ==> route["recovery/verification-route.md"]:::added
    verification ==> findings["recovery/verification-task.md"]:::added
    conductor -- reads --> journal[("AEGIS task journal")]
    conductor ==> evidence[("state.json validation_evidence")]
    conductor ==> texts["approval comment, MR/PR"]:::changed
```

## Sequence

```mermaid
sequenceDiagram
    participant agent
    participant journal
    participant conductor
    participant verifier
    agent->>journal: validate closes the task
    conductor->>journal: read stage done, log, deviations
    conductor->>conductor: save evidence and fingerprint
    conductor->>verifier: ticket, files, diff, report, deviations
    verifier-->>conductor: changes requested
    conductor->>agent: return the task to validate
    agent->>journal: advance --to validate
    conductor->>agent: findings, at validate
    agent->>journal: record the corrections, close the task
    conductor->>conductor: save new evidence and fingerprint
    conductor->>verifier: the new candidate
    verifier-->>conductor: pass
```

## State

```mermaid
stateDiagram-v2
    [*] --> Closed: task done, evidence saved
    Closed --> Verified: pass
    Closed --> Returning: changes requested, round and two launches left
    Closed --> Returning: candidate or target changed
    Returning --> Validating: agent returned the task
    Returning --> Failed: attempts used up
    Validating --> Closed: agent closed the task
    Closed --> Presented: approval on, no pass
    Closed --> Failed: approval off, no pass
    Failed --> Closed: Retry, verdict missing
    Failed --> Returning: Retry, verdict negative
    Verified --> Presented: approval on
    Verified --> Published: approval off
```
