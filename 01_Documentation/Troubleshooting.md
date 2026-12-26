# Troubleshooting

## The interface does not open

On a Linux server run `adore-server status` first; it names the cause. See
[Common failures](Administrator_Guide.md#common-failures). The rest of this section is
about the portable start command.

Keep the start window visible and read its error. Check `logs/launcher.log` in
the ADORE data directory. The package-root README gives the default data paths.

- An occupied port can be changed with `--port 8766` on the start script.
- Starting the same data home again reuses its existing instance.
- Damaged or incomplete media should be replaced by a fresh complete extraction.
- The data directory must remain writable. The application folder and user data
  are separate; do not copy a live database into a different package folder.

If the browser did not open automatically, open the displayed local address.
Use the stop wrapper before updating or replacing the application.

## Project checks fail

Read each failed check during enrollment or use **Summary → Check host
prerequisites** for a saved project. Correct the prerequisite on the ADORE host
and rerun the check. Unverified means there is no current evidence of success.

| Check | What to verify |
|---|---|
| Git or repository access | Git is installed; the remote URL, SSH key or HTTPS access works under the ADORE OS account. |
| Forge CLI or authentication | The selected tea/gh/glab or Azure CLI with azure-devops is available and authenticated for the intended scope. The Gitea tea login field is a saved login name. |
| Container runtime | The selected Docker/Podman runtime is available to that account and the chosen image already exists locally. |
| Executor | The selected native installation or image contains the agent and required project tools. |
| Local Linux process control | `ADORE_LOCAL_CGROUP_ROOT` in the service environment names a writable, delegated cgroup v2 root with `cgroup.kill`. `adore-server` sets this up. |
| AEGIS or target branch | The selected branch exists. With AEGIS requires a usable installation; Without AEGIS bypasses it even when installed. |
| Model connection | The model ID, existing executor sign-in or configured provider credentials and endpoint are correct. Use the separate connection test when required. |

## Managed Pi is unavailable

Run `adore pi verify` on the ADORE host under its service account. The offline
package includes the managed Node/Pi installation; extract the whole archive.
For online/source installations prepare Node/npm, then run `adore pi install`
and `adore pi verify`. Pi is the only supported executor; a manually entered
launch command or another personal Pi installation is not a replacement.

Verify provider authentication separately in **Agent and model**. Use **Test AI
connection** only when you want a real provider request. A successful local
installation check alone does not prove model access.

## A clone folder cannot be selected

The dialog browses the ADORE host, not the browser computer. Choose an existing
readable directory, or enter a more specific location when the list is limited.
Links, UNC/device paths and mapped Windows network drives are not browsed.

Use one new subfolder name, without path separators, or clear it to use the
selected directory itself. Selection creates nothing. Project creation verifies
the destination and can reuse only a clone of the same repository. Manual path
entry remains available; **Automatic location** restores the proposed destination.

## A job stops or needs help

Open its details and read the recorded failure or requested clarification. Check
the host and saved configuration before using Retry. Approval applies to the
exact displayed candidate; changed work can require fresh review.

An AI review that is **Not completed** gave no valid verdict. Its comment on the PR/MR and Job details name the
reason, for example the time limit, the provider sign-in or a used-up budget. The PR/MR stays open, and ADORE
does not repeat the review of that version; correct the cause before the next revision. "The job's files are no
longer the published version" usually means that a process started by the agent still writes files; ignore or stop
writing them. "The saved answers to the agent's questions are missing or damaged" means that `clarification.json` or
`journal.jsonl` of the job was changed or deleted, or comes from another build; the log names the file. An AI review that stays **Waiting** has no free place within the limit of concurrent jobs. The help
page about jobs in ADORE explains the AI review.

When ADORE answers `agent-revise` with a comment instead of a revision, the last revision round is used or the
job's budget is too small for another one. Raise the limit that the comment names and add the label again.

**Revision round n ended without a change** in a comment on the PR/MR means that the agent left the version as it is.
Read its report there. To insist on a change, say in a comment what you expect and add `agent-revise`. A pipeline that
stays failed for this version starts no other repair by itself.

**ADORE cannot post a comment on the PR/MR** on the job page means that the forge refuses it. AI reviews, corrections,
pipeline repairs or the answer to the revision label wait until then. Check the reason shown, the sign-in and
the permissions of ADORE's account on the forge; ADORE tries again at each check.

Pausing monitoring stops new automatic pickup. Use job actions explicitly to
cancel or release existing work. Keep evidence and worktrees while diagnosing a
failure; avoid editing run-state files or deleting process records by hand.
The in-app job lifecycle help explains each state and its available actions.

## A cancelled job cannot start again

Open its **Restart job** action in Jobs or Tickets, choose the workflow and
confirm. Only the latest cancelled execution can restart; an older execution
links to its newer job. Restart requires an open eligible ticket, capacity and
verified cleanup. Required cancellation notifications must finish first. Refresh
Job details if the confirmed state changed. The earlier conversation is retained;
it is not resumed in the fresh execution.

## Settings cannot be saved

Brief Windows file locks are retried automatically. If saving still fails, check
file access and choose **Apply change** again. The reviewed change is retained;
avoid editing the active configuration while applying it.

## Before sharing diagnostics

Retain the error, time, project/job identifier and relevant log excerpt. Add the
version and commit that **About** shows. Remove
passwords, tokens and provider credentials. Keep the complete original evidence
and a backup before making recovery changes.

[Back to the user guide](README.md) · [Administration](Administrator_Guide.md)
