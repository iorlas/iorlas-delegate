---
name: delegate
description: Run detached delegates and inspect, stop, or resume their sessions.
---
Use the delegate MCP tools for independent tasks.
Call `run` with a brief and role: scout, implement, review, or design.
Never pick a harness or model unless the user names one.
For an explicit request, pass the named harness/model and effort.
Runs survive the calling session; use `sessions` to inspect progress and results.
Sessions default to this parent; use scope `all` for machine-wide sessions.
Read the returned transcript file path when you need the worker's full record.
Use `stop` with the session id to stop a worker.
Use `resume` with the session id and optional brief to continue its vendor session.
Report missing transcripts, failures, and uncertain stop results plainly.
Git operations belong to the coordinator; workers leave changes uncommitted.
