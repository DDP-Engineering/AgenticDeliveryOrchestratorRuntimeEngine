# Tickets for automatic pickup

ADORE picks up tickets from your forge repository (GitHub, GitLab, Gitea or Azure DevOps Services) when they carry the right labels, and you can also start one by hand. This article covers labels, eligibility and the Tickets view.


Tickets with the configured epic type label are not picked up or started. Manual Start remains available for eligible tickets while Monitoring is Paused.

Start is confirmed after the job is durably admitted and taken by the worker. The job then has its own progress and outcome. A queued or running command alone does not confirm admission. Cancel is confirmed only after the job has stopped with a saved cancellation result. Queueing the request or sending a stop signal does not confirm cancellation. If the result is uncertain, inspect the job before retrying.

Each project appears when its tickets arrive. Separate messages track simultaneous ticket commands.

## How pickup works {#how-pickup-works}

Each project has a **Monitoring** state, shown as **Active** or **Paused** in the Projects table and on the project's Summary tab. While monitoring is Active, ADORE checks the repository for ready tickets at a regular interval (60 seconds by default; see **Ticket check interval (seconds)** in [Project settings](/help/settings)). It takes the eligible ticket with the highest priority first (P1, then P2, then P3), then the lowest number, and advances jobs up to this project’s parallel limit.

An administrator can use **Pause monitoring** and **Activate monitoring** on the project's Summary tab. Paused monitoring stops automatic pickups; running jobs continue.

Once a ticket is eligible, ADORE fetches the target branch and starts from the fetched commit. In auto mode, it checks AEGIS compatibility at that commit, or selects Direct if AEGIS is absent. Restart checks the target before cleanup. `workflow.mode = "direct"` skips AEGIS. Manual Start chooses its workflow explicitly. The agent owns repository checks in both workflows; ADORE retains approval and publication controls. See [Repository workflows](/help/projects#workflows).

## Azure Work Items and PR labels {#azure-tags}

For Azure DevOps Services, only the configured exact project and repository-owned Area Path are eligible. Allowed Work Item types and terminal states follow the project's process settings; child areas are not included. HTML Description and Acceptance Criteria become readable text. Native priority is informational: configured priority tags still control ranking and readiness. Ready, hold/exclude, status, answered and candidate approval are Work Item tags. Revision is a separate PR label; put it on the Pull Request, not the Work Item. The label helper verifies access and names available on attachment, not a repository label catalog. It creates no dummy Work Item or PR and preserves unrelated human tags.

## Create the labels first {#labels}

GitHub and Gitea reject an unknown label name, so a missing label makes status updates fail. All labels below must exist in the forge repository before the first run. ADORE creates the missing ones when you add a project (**Create the ADORE labels in the repository**, ticked by default in Review and create) or when you press **Create missing labels** in Settings → Repository; it never changes or deletes existing labels, and lists what it created, what already existed and what failed (for example when the server's forge account may not create labels). The names are defaults; rename one only together with its project setting.

| Label | Purpose |
|---|---|
| `agent-ready` | You add it to offer a ticket for pickup. ADORE replaces it with the working label when the job starts. |
| `agent-working` | ADORE sets it while it works, publishes and waits for your approval. |
| `agent-clarify` | ADORE sets it when it has asked a question and waits for an answer. |
| `agent-answered` | You add it after replying to a question. |
| `agent-mr` | ADORE sets it after publishing the MR/PR, while it waits for human review. |
| `agent-failed` | ADORE sets it when a job fails. |
| `agent-done` | ADORE sets it after a person has merged the MR/PR. |
| `agent-approved` | You add it on the ticket to approve publishing the presented candidate. |
| `agent-revise` | A reviewer adds it on the MR/PR to request a revision round. |

ADORE removes the lifecycle labels it is not applying on every status update, so all must exist. Adding a status label by hand does not change the job.

## What makes a ticket eligible {#eligible-tickets}

A ticket is picked up only when every rule holds. They are checked in this order:

1. The ticket is open.
2. It has the ready label (`agent-ready`).
3. It does not have the hold label (`agent-hold`). Removing the hold label makes the ticket eligible again.
4. It does not have the exclusion label (`no-agent`, setting **Exclude from pickup label**). It wins over the ready label. Removing it restores eligibility; adding it does not stop a job already started.
5. ADORE has no job for the ticket yet.
6. It has a priority label: `P1`, `P2` or `P3`. **Require ticket priority label** is on by default.
7. If **Require ticket acceptance criteria** is on, the description contains the words acceptance criteria (any case) or an unchecked task item, `- [ ]`. This check is off by default.

Optional labels shape the job: `bug` or `fix` makes a fix task, `change` a change task, and any other ticket a feature task.

## Reviewing and starting tickets {#tickets-view}

Use **Tickets** in the sidebar for all authorized projects or one selected project, or the separate **Tickets** tab in a project. Both read automatically on opening; the global page also rereads after scope changes. **Read tickets** remains the manual refresh. Jobs retains its search, filters and pagination.

Click Number, Project, Title, Labels or Status to sort ascending; click the active heading again to reverse the order. Project appears only when several projects are shown. Sorting covers all loaded tickets before pagination, returns to the first page and stays selected after Read tickets. The same controls are available in the project’s Tickets tab.

The page reads up to 500 open tickets. More than 10 tickets are shown a page at a time: choose 10, 25, 50 or All in **Rows per page**, and move with **Previous** and **Next**; the pager shows the page number of the page count. Each row shows the number in a narrow column alongside the title, labels, Status and actions. Status names what blocks a ticket:

| Status | Meaning |
|---|---|
| Ready to start | Every rule holds. |
| Missing label ... | The ready label is absent. |
| On hold or Excluded from ADORE | The hold or exclusion label is present. |
| Missing priority label | No priority label. |
| Missing acceptance criteria | Required text not found. |
| Has a job or Job: ... | ADORE already has a job; the job state is shown. |
| Not open | The ticket is closed. |

**Start** queues a job; the worker still applies the usual gates. If the ticket lacks the ready or a priority label, ADORE asks you to confirm, lets you choose a priority, and **Add labels and start** adds them in the repository first. Start is unavailable for closed, held or excluded tickets, tickets missing required acceptance criteria, and tickets with a job. **Retry** replaces Start when the job failed. **Stop** asks for confirmation, cancels an unfinished job and removes the ready label so monitoring does not pick the ticket up again. **Details** shows description and comments.

**Start** manually starts only the selected ticket, including while **Monitoring** is **Paused**, and keeps monitoring paused. Capacity, repository workflow, eligibility, conductor locks and approval checks still apply. A failed operation displays its concrete reason; if the result is invalid or uncertain, inspect the host logs before retrying.

On desktop, Start or Retry, Stop and Details or Hide details stay on one row, aligned to the right with the Actions heading. On narrow screens, the buttons can wrap to keep them within the page.

## Reading descriptions and comments {#reading-bodies}

**Details** opens descriptions and comments as **Rendered** Markdown by default. Headings, emphasis, code, nested lists, read-only task lists, quotes, tables and links are formatted for reading; an empty description keeps **No description.**

Use **Body display** on the right of the **Description** heading, with its label and selector on one line to choose **Rendered** or **Markdown source** for all open descriptions and comments. Source shows the exact text received from the repository, including spaces and line breaks. Your account retains a successfully saved choice across projects, reloads and browsers; another signed-in browser reads it on its next sign-in or reload. If saving fails, an error appears and the last saved mode returns; choose again to retry.

HTML stays visible as text, not executable content. Only absolute http, https and mailto links are clickable and open separately. Images never load automatically: **Image not loaded** and any alternative text appear instead. Wide code, source and tables scroll within their own regions, which you can focus with the keyboard. Task checkboxes cannot change the ticket.

## Checklist for a first ticket {#checklist}

1. Create all nine labels in the forge repository.
2. For automatic pickup, check that Monitoring is Active; for manual Start, it may stay Paused.
3. Write a clear title and a description with acceptance criteria.
4. Add a priority label, and optionally `bug`, `fix` or `change`.
5. Add `agent-ready` last.
6. Wait for the next check, or press **Read tickets** and **Start**.
7. Follow the job in [Job lifecycle](/help/jobs). Terms are in the [Glossary](/help/glossary).

## Choose the workflow {#workflow-choice}

In **Job actions**, choose **Abandon and restart with AEGIS** or **Abandon and restart without AEGIS** for a fresh job, then accept the short browser confirmation that discards existing work. Missing AEGIS disables its action. Tickets keeps its **Workflow** selector before **Start**. **Retry**, continuation and review corrections retain the saved workflow and the same Pi conversation.

In Tickets, Workflow, any required Priority, Add labels and start, and Cancel share one compact row on wide screens and wrap on small screens.

## Restart cancelled jobs {#restart-cancelled}

A cancelled ticket offers **Restart job**. Select the workflow in the compact confirmation row and confirm a fresh execution. The cancelled history stays available; normal capacity, eligibility and authorization rules still apply.

See [Restart cancelled jobs](/help/jobs#restart-cancelled) for history navigation and explicit cleanup.
