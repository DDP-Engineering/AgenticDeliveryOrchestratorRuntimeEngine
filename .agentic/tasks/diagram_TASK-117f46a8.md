# TASK-117f46a8 diagrams

Illustrates `## Design` in `TASK-117f46a8.md`. The Design text is authoritative.

Added: queue, panel. Changed: conductor, gate, worker, wrapper, diagnose, record, api.
Unchanged: journal, one-shot session.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    gate["executor GateRun.failure"]:::changed ==> conductor["orchestrator failure events"]:::changed
    conductor ==> journal[("journal.jsonl")]
    journal ==> queue["web.diagnosis_queue"]:::added
    record[("diagnosis.json")]:::changed ==> queue
    queue ==> worker["supervisor.ProjectWorker"]:::changed
    worker ==> wrapper["processes.ProcessTree"]:::changed
    wrapper ==> diagnose["adore diagnose"]:::changed
    diagnose ==> shot["run_one_shot"]
    diagnose ==> record
    api["web.app diagnosis routes"]:::changed ==> record
    panel["JobDiagnosis.tsx"]:::added ==> api
```

## Sequence

```mermaid
sequenceDiagram
    participant conductor
    participant worker as ProjectWorker
    participant diagnose as adore diagnose
    participant record as diagnosis.json
    participant page as job page
    conductor->>conductor: save failed state, journal mark, post comment
    worker->>worker: job free, comment posted, no record of this failure
    worker->>record: running
    worker->>diagnose: start with a stop time
    page->>record: read: running
    alt answer
        diagnose->>record: completed or unavailable
    else worker stops
        worker->>diagnose: close the pipe
        diagnose->>diagnose: remove container or native scope
        diagnose->>record: unavailable, cancelled
    end
    page->>record: read: result
```

## State

```mermaid
stateDiagram-v2
    [*] --> running: automatic start
    [*] --> requested: user asks
    requested --> running: worker starts it
    requested --> unavailable: job retried first
    running --> completed: valid answer
    running --> unavailable: any other end
    completed --> requested: diagnose again
    unavailable --> requested: diagnose again
    completed --> running: new failure
    unavailable --> running: new failure
```
