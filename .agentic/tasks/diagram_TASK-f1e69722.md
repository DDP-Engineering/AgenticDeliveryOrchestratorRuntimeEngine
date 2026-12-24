# TASK-f1e69722 diagrams

Illustrates `## Design` in `TASK-f1e69722.md`. The Design text is authoritative.

Added: diagnosis, answer, redaction, question, record. Changed: cli, config, state.
Unchanged: one_shot, job state and journal, session recording, worktree.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    cli["cli diagnose"]:::changed ==> diagnosis["diagnosis.diagnose"]:::added
    config["config [diagnosis]"]:::changed ==> diagnosis
    job[("state.json, journal.jsonl")] ==> diagnosis
    recording[("io/output.jsonl")] ==> diagnosis
    worktree["Git worktree"] ==> diagnosis
    diagnosis ==> redaction["redaction.redact_text"]:::added
    diagnosis ==> question["prompts/diagnosis/question.md"]:::added
    diagnosis ==> one_shot["executor.one_shot.run_one_shot"]
    diagnosis ==> answer["executor.answer.final_json_object"]:::added
    diagnosis ==> state["StateStore.save_diagnosis"]:::changed
    state ==> record[("diagnosis.json")]:::added
```

## Sequence

```mermaid
sequenceDiagram
    participant User
    participant diagnose as diagnosis.diagnose
    participant store as StateStore
    participant shot as run_one_shot
    User->>diagnose: adore diagnose run-id
    diagnose->>store: read state and journal, no lock
    diagnose->>diagnose: build, redact and limit the packet
    diagnose->>shot: one prompt, no tools
    Note over User,store: Retry can run here
    shot-->>diagnose: reason, output, usage
    diagnose->>diagnose: check the answer
    diagnose->>store: save_diagnosis if the job still exists
    diagnose-->>User: answer, or the reason it is unavailable
```

## State

```mermaid
stateDiagram-v2
    [*] --> completed: valid answer
    [*] --> unavailable: any other end
    completed --> completed: diagnosed again
    unavailable --> completed: diagnosed again
    completed --> old: job retried
    unavailable --> old: job retried
    old --> completed: new failure diagnosed
    old --> [*]: job deleted
```
