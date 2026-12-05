# D-038: shared model during approvals, with safeguards (plus audit fixes 1 and 2)

> 2026-12-05.
>
> | | |
> |---|---|
> | **Branch** | `d038-approval-safeguards`, cut from SEC-02 `7442199` |
> | **State** | Uncommitted, awaiting review. `main` is untouched. |
>
> **Evidence labels:** **[V]** verified by running it; **[A]** assumption.

## 1. What changed and why

**Before:** a task waiting for your approval held the single model lock. Chat and every other task waited, for up to 30 minutes (the approval timeout).

**Now:** the waiting task lends the model out and takes it back after your answer. This was approved only on condition that the safeguards below exist and pass first.

| Safeguard | File | Behaviour |
|---|---|---|
| **File pre-image binding** | `agent/loop.py` `_preimage`, `_request`, `_execute` | For `write_file`/`edit_file` approvals, the SHA-256 of the target file (or "absent") is part of `action_hash`. Right before the write, it is checked again. If the file changed, the write is **refused**, a warning is shown, and the model is told to re-read the file. Only hashed when an approval is actually asked. |
| **Single-use approval ids** | `agent/service.py` `answer` | An id that was already answered is rejected (409), even while the task is still processing the first answer. |
| **Per-folder write lease** | `agent/service.py` `_take_folder` / `_free_folder` | A task that can write (not Read-only) holds its project folder from start to end. Another writing task in the **same, a parent or a child** folder waits as *queued*. Read-only tasks and chat are not blocked. Stop works while waiting. |
| **Model lent during approval** | `agent/service.py` `_approver`, `_take_model`, `RELEASE_MODEL_WHILE_WAITING` | The lock is released only during the approval wait, and re-taken with the same Stop-aware wait as at task start. **One model call at a time still holds** (the 8 GB rule). Setting `RELEASE_MODEL_WHILE_WAITING = False` restores the old behaviour. |

### Audit 2026-12-05 fixes, done on the same branch (approved)

1. **Journal record failures now block the action** (`agent/service.py` `_record`, `Session.push`). The real app swallowed a failed `op_started` save, so the action ran unrecorded. Now the error reaches the agent, which refuses the action (P-3). The unrecorded event is also removed from the live transcript.
2. **Undo never overwrites later edits** (`agent/tools.py` `_mark_changed`, `undo_all`; `agent/service.py` `undo`). OMNI remembers a hash of what the task last wrote to each file. Undo restores only files that still match it; others are kept and listed in a warning.

## 2. Tests [V]

**New tests:** `tests/test_d038_safeguards.py` (12) and `tests/test_audit_fixes.py` (3).

**Before the code changes:** 9 of the 11 initial D-038 tests failed and all 3 audit tests failed. The two that passed were the unchanged-file and Stop-while-waiting cases, which already worked.

| Case | Test |
|---|---|
| File changed after the preview → write refused, newer content kept, nothing journaled | `test_write_refused_when_the_file_changed_after_the_preview` |
| File created after an "absent" preview → refused | `test_write_refused_when_a_new_file_appeared_after_the_preview` |
| Unchanged file → applied | `test_unchanged_file_is_written_after_approval` |
| Hash differs when only the file content differs | `test_action_hash_binds_the_file_content` |
| Approval id works once | `test_an_approval_id_works_once` |
| Chat answers while a task waits (< 1 s); never two model calls at once | `test_chat_works_while_a_task_waits_for_approval` |
| A task in another folder runs while the first waits | `test_a_task_in_another_folder_runs_while_the_first_waits` |
| Same folder → queued until the first ends; both files written | `test_a_second_writing_task_in_the_same_folder_waits_for_the_first` |
| Parent/child folders share one lease | `test_nested_folders_share_one_write_lease` |
| Read-only task in the same folder not blocked | `test_a_read_only_task_in_the_same_folder_is_not_blocked` |
| Stop while waiting frees the model lock and the folder within 1 s | `test_stop_while_waiting_releases_everything` |
| Resume waits for the model; Stop works during that wait | `test_resume_waits_for_the_model_and_stop_still_works_then` |
| Real service: failed `op_started` save → file unchanged | `test_action_is_not_run_when_its_journal_record_cannot_be_saved` |
| Undo keeps a file edited after the task, undoes the rest | `test_undo_keeps_changes_made_after_the_task` |
| Undo through the service reports kept files | `test_undo_through_the_service_reports_skipped_files` |

**Full suite**, with a real Python on PATH: **252 passed, 1 skipped**, in three consecutive runs after the fixes.

## 3. Live check through the source run [V]

`scripts/start.py`, with a fresh config, the scripted fake model and project folder `d038/p1`:

1. Task A started and stopped at its edit approval.
2. **While A waited:** a chat message got its answer in **50 ms**. Before D-038 this returned "model busy".
3. Task B in the same folder: **queued** (folder lease).
4. `calc.py` was edited outside OMNI, then A's (now stale) edit was approved in the UI. The transcript showed "*calc.py changed since you approved this change, so it was not applied*", and the outside edit was intact on disk.
5. A was stopped. B immediately took the folder and reached its approval. It was approved and finished `done`, changing `calc.py`.
6. `calc.py` was edited outside OMNI again, then **Undo** was pressed on B: `restored: []`, and the later edit was kept.
7. Audit chain: intact.

## 4. Known limits

- **Commands aren't covered by pre-image binding.** `run_command` and `git_commit` have no single target file. The folder lease stops *other OMNI tasks*, but your own edits during a pending command approval aren't detected.
- **Tiny check-to-write window [A].** A file can still change in the instant between the pre-image check and the write. The window is a few milliseconds.
- **Model reload cost [not measured].** If chat uses a different Ollama model while a task waits, Ollama may unload the task's model on 8 GB, and resuming the task reloads it. That costs time, not correctness.
- **The flaky restore test** `test_api_reports_history_error_and_restores` failed 3 times across about 15 full runs before these fixes, and in **0 of 9** runs after them. The cause is unconfirmed, and its failure output was never captured.
