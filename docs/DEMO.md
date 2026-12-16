# 60-second demo script

Record your screen (QuickTime or Cmd+Shift+5 on a Mac) with Claude Desktop open and the Daylight MCP server connected (see the README).

| Seconds | Say / do |
|---|---|
| 0-10 | "I built an MCP server for my planner, so Claude can plan my day." Show the empty week in the web app (`make run`, http://127.0.0.1:5500). |
| 10-25 | Ask Claude: *"What does my week look like? Find 90 minutes for deep work on Thursday and book it."* It calls `get_week`, `find_free_slots`, `add_task`. |
| 25-40 | Ask: *"Book a dentist appointment on Thursday at 10:00."* If it clashes, Claude says why and offers another time. This is the moment to show. |
| 40-55 | Refresh the web app: the tasks Claude created are there. |
| 55-60 | "Open source, 139+ tests, CI, Docker. Link below." |

Tips: use a date in the future (past dates are refused), keep the calendar small so the clash is easy to see, and trim the recording to under 60 seconds.
