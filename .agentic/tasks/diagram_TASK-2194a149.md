# TASK-2194a149 diagrams

Illustrates `## Design` in `TASK-2194a149.md`. The Design text is authoritative.

Added: verification, question, findings. Changed: conductor, worktrees, launcher, rpc,
config, jobs, settings. Unchanged: evidence store, forge.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    settings["Settings page"]:::changed ==> config["config [verifier]"]:::changed
    config ==> conductor["orchestrator _conduct_direct"]:::changed
    conductor ==> worktrees["isolation candidate_changes"]:::changed
    conductor ==> verification["verification.py"]:::added
    verification ==> question["verification/question.md"]:::added
    conductor ==> launcher["launcher.run_gate"]:::changed
    launcher ==> rpc["pi_rpc final_message"]:::changed
    rpc ==> verification
    conductor ==> findings["recovery/verification-findings.md"]:::added
    conductor ==> evidence[("state.json validation_evidence")]
    conductor ==> forge["approval comment, MR/PR"]
    conductor ==> jobs["web.jobs journal reader"]:::changed
```

## Sequence

```mermaid
sequenceDiagram
    participant conductor
    participant git as worktree
    participant pi as verifier session
    participant forge
    conductor->>git: checkpoint, integrate target, fingerprint
    conductor->>git: changed files and diff
    conductor->>pi: question, diff file, read-only tools
    pi-->>conductor: final message
    conductor->>git: fingerprint and target again
    alt target moved meanwhile
        conductor->>conductor: void the verdict, integrate and verify again
    else candidate changed by itself
        conductor->>conductor: void the verdict, not completed without another session
    else pass
        conductor->>forge: approval comment, or publish
    else changes requested, round left
        conductor->>conductor: back to build with the findings
    else changes requested or not completed
        conductor->>forge: approval comment with the verdict, or stop the job
    end
```

## State

```mermaid
stateDiagram-v2
    [*] --> validate: implementation completed
    validate --> done: pass
    validate --> build: changes requested, round left
    build --> validate: findings handled
    validate --> done: approval on, rejected or not completed
    validate --> failed: approval off, rejected or not completed
    failed --> validate: Retry after VERIFICATION_UNAVAILABLE
    failed --> build: Retry after VERIFICATION_REJECTED
```
