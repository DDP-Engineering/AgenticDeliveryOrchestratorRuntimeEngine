# TASK-e50a26b9 diagrams

Illustrates `## Design` in `TASK-e50a26b9.md`. The Design text is authoritative.

Added: tls, private, address. Changed: main. Unchanged: app, uvicorn, files.

## Structure

```mermaid
flowchart LR
    classDef added fill:#e1f5ee,stroke:#0f6e56
    classDef changed fill:#faeeda,stroke:#854f0b
    classDef removed stroke-dasharray:4 3
    main["web/server.py main"]:::changed ==> tls["_tls_context"]:::added
    tls ==> private["_check_private"]:::added
    tls ==> files[("certificate and key")]
    main ==> address["_check_address"]:::added
    main --> app["web/app.py create_app"]
    main -- ssl_context_factory --> uvicorn["uvicorn.run"]
```

## Sequence

```mermaid
sequenceDiagram
    participant systemd
    participant main
    participant tls as _tls_context
    participant address as _check_address
    participant uvicorn
    systemd->>main: --host --port --tls-cert --tls-key
    main->>tls: paths
    tls-->>main: context, or StartError
    main->>address: host and port
    address-->>main: free, or StartError
    main->>uvicorn: application and context
    main-->>systemd: on StartError one line and code 2
```

## State

Not drawn: the change adds no lifecycle.
