# 2-minute demo video script (Claude Desktop)

Record your screen with Claude Desktop on the left and a terminal on the right showing
`tail -f data/audit.jsonl`, so viewers see each tool call land in the audit log.

| Time | On screen | Say / type |
|---|---|---|
| 0:00–0:10 | Title card or the README | "This is Claude connected to a company's CRM through a custom MCP server. Everything you'll see is a real tool call." |
| 0:10–0:30 | Claude | Type: **"Give me a sales report for the last 30 days, by segment."** Point at the numbers and the audit log line. |
| 0:30–0:55 | Claude | Type: **"Which customers haven't ordered in 60 days and are worth more than $5,000?"** |
| 0:55–1:20 | Claude | Type: **"Summarize the top one for me. What should sales say to them?"** |
| 1:20–1:45 | Claude asks to approve the write tool; click Allow | Type: **"Add a note to each of them: win-back offer planned, and create a call task for next Friday."** Show the approval prompt: "The AI asks before it changes anything." |
| 1:45–1:55 | Terminal | Show the audit log lines for the writes. "Every call is logged." |
| 1:55–2:00 | README | "I build MCP servers like this for HubSpot, Salesforce, Postgres or your own API. Link in my Upwork profile." |

Tip: run `crm-mcp-seed --reset` before each take so the data starts fresh.
