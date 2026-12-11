---
name: delegate
description: Run detached delegates and inspect, stop, or resume their sessions.
---
Use the delegate MCP tools for independent tasks.
`run`: brief plus role (scout, implement, review, design). Never pick harness or model unless the user names one; then pass it with effort. Pass `owner`: your session title.
Runs outlive this session; `sessions` shows progress (scope `all` for machine-wide). Read the returned transcript path for the full record.
`stop` and `resume` take the session id.
Report missing transcripts, failures, uncertain stops plainly.
Workers leave changes uncommitted; git is the coordinator's.
After `run`/`resume`, open the result's "Live view" URL with `mcp__Claude_Browser__` `preview_start`. If those tools are off or refuse it, give the URL as a link and say Browser tools is off.
