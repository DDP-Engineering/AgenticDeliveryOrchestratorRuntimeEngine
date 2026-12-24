# TASK-3a5e91d0 diagrams

Illustrates `## Design` in `TASK-3a5e91d0.md`. The Design text is authoritative.

Added: reader, panel. Changed: launcher, conductor, api, sessions, timeline, sessionview, composer.
Unchanged: rules, state, journal, inbox, lock.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    conductor["orchestrator _launch_stage"]:::changed ==> launcher["executor/launcher.py live marker"]:::changed
    conductor -- message for the implementer --> inbox[("instruction inbox")]
    state[("state.json validation_evidence")] ==> reader["web/job_verification.py"]:::added
    journal[("journal.jsonl")] ==> reader
    lock["kernel lock of the job"] -- only for an open launch --> reader
    reader -- checks each record --> rules["verification.saved_record"]
    reader ==> api["web/app.py GET verification"]:::changed
    api ==> panel["JobVerification.tsx"]:::added
    launcher ==> sessions["web/executor_session.py"]:::changed
    sessions ==> sessionview["SessionView.tsx"]:::changed
    journal ==> timeline["web/jobs.py timeline"]:::changed
    timeline -- opens the session --> sessionview
    sessionview ==> composer["InstructionComposer.tsx"]:::changed
    composer ==> inbox
```

## Sequence

```mermaid
sequenceDiagram
    participant person
    participant page
    participant server
    participant conductor
    participant verifier
    participant agent
    conductor->>verifier: read-only session, live marker
    page->>server: verification?
    server-->>page: running
    person->>page: Queue message
    page->>server: message waits in the inbox
    verifier-->>conductor: changes requested
    conductor->>conductor: journal result and correction
    page->>server: verification?
    server-->>page: correcting, with the verdict
    conductor->>agent: AEGIS only, return the task, no message
    conductor->>agent: findings and the message
    agent-->>conductor: corrected candidate
    conductor->>verifier: the new candidate
    verifier-->>conductor: pass
    server-->>page: current, passed
```

## State

```mermaid
stateDiagram-v2
    [*] --> none: no verification
    none --> running: launch, conductor owns the job
    running --> interrupted: conductor gone, job stopped or retried
    interrupted --> running: next launch
    running --> current: result saved
    current --> correcting: verification-correction
    correcting --> correction_stopped: job no longer works
    correction_stopped --> correcting: Retry
    correcting --> running: next launch
    current --> outdated: candidate or target changed
    running --> outdated: result void
    outdated --> running: next launch
```
