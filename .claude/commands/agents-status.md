---
description: Show each agent's usage against its daily budget and the running tasks
allowed-tools: Bash(python tools/ma.py status)
---
!`python tools/ma.py status`

Show the status above to the user as-is. If any agent is marked PAUSED, say which one, and ask whether to move its pending work to another agent (follow the routing in CLAUDE.md).
