# Open review items

## UX review

- **First job.** Review the confirmation before launch. Show the repository,
  target branch, execution environment, effective workflow and publication
  intent. Review direct ticket lookup by number or URL when the list is truncated.
- **Tickets (R6).** Review progress across projects, retry for one failed
  project and which selections to retain on refresh.
- **Jobs (R7, R8).** Restore list position and filters when closing a job.
  Explain which job prevents safe admission and why. Review how to distinguish
  time spent waiting from the last background check.
- **Human decisions.** Review the missing conditions in clarification, the
  evidence needed for approval, and guidance for Retry, Restart, uncertain
  external actions and runs with no changes.
- **Mobile and Romanian labels.** Review title and action placement, pending
  approval versus stage completion, duplicate navigation, and terminology for
  jobs and consumption. Keep unknown consumption distinct from reported zero.

## Technical follow-up

- **Jobs and worker performance (R10, R11).** Measure files read, response size
  and latency for a ten-row page at 10, 100 and 1,000 jobs. Measure idle CPU and
  I/O, and Cancel pickup latency. Use the same data for comparisons. Evaluate
  further pagination or polling changes after measuring.
- **Gitea PR lookup.** A string made entirely of digits is still treated as a
  PR number. Verify the supported branch-template contract before deciding
  whether head-branch lookup needs its own entry point.
- **Azure DevOps PR comments.** Confirm the effect of active comment threads in
  a live project with a policy that requires resolved comments. This requires
  operator authorization.
- **Settings refresh.** Verify that a transient read failure and the read
  following a successful save give clear feedback and show the correct revision.
- **Windows offline package.** Verify full-package checks on slower hosts. The
  release needed a temporary extension of the 180-second verification timeout.

## Operator decisions

- Confirm that the credential flagged in the November review was rotated.
  Review historical repository exposure as a separate operator decision.
- Revisit image provenance pins and any additional isolation policy with the
  operator. The current trust boundaries are documented in
  [Security and credentials](../01_Documentation/Security_And_Credentials.md).
