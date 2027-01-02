# Use GTM Suite from Claude or Antigravity

GTM Suite has a built-in connector (an MCP server) at `/mcp`. Plug it into Claude Desktop, Claude Code
or Antigravity and you can run the four main pillars by chatting, without opening the portal:

- "What needs me today for AssignXperts?"
- "Find new community threads for Humble and draft replies for the best 3."
- "Show reply #42 in full." then "Make it shorter and mention Shopify speed."
- "Generate this week's content plan for LinkedIn and Instagram."
- "Pull AssignXperts leads with a verified email." / "Any email replies?"
- "Approve #42." (you get a preview first; nothing happens until you say yes)

## Rules it follows

- **One brand per request.** Every tool takes `company` = `humble_solutions` or `assignxperts`. The other
  brand's threads, leads, emails and plans are never visible. A pillar that is off for a brand refuses to run.
- **Drafts only, unless you confirm.** Writing and rewriting only creates drafts in the Inbox. Approving,
  marking posted, pausing and the kill switch return a preview and a one-time `confirm_token`; the action runs
  only when `confirm_action` is called with it after you agree. Stop all sending and every send check still apply.
- **Your own token.** Each teammate gets a token; confirmations belong to the person who asked.

## Local (testing on your computer)

With `AUTH_ENABLED=false` and no `MCP_TOKENS` set, the local API accepts connector calls without a token.
Start the API (`python cli.py serve --port 8000`), then:

**Claude Code**

```powershell
claude mcp add --transport http gtm-suite http://localhost:8000/mcp
```

**Claude Desktop** (Settings > Developer > Edit config, then restart Claude Desktop). Desktop talks to
local HTTP servers through the small `mcp-remote` bridge:

```json
{
  "mcpServers": {
    "gtm-suite": { "command": "npx", "args": ["-y", "mcp-remote", "http://localhost:8000/mcp"] }
  }
}
```

**Antigravity**: open the MCP servers settings, choose to edit the raw config, and add a server with the URL
`http://localhost:8000/mcp` (HTTP transport). If your version only accepts command-based servers, use the same
`npx -y mcp-remote http://localhost:8000/mcp` command as Claude Desktop.

Quick check without any AI app:

```powershell
curl.exe -s -X POST http://localhost:8000/mcp -H "Content-Type: application/json" -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}'
```

## Live (gtm.assignx.com)

1. Make one token per teammate (32+ random characters), for example:
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
2. On the server, add them to `/opt/gtm-suite/.env` and restart the API:
   `MCP_TOKENS=shubham:<token1>,riya:<token2>`
3. If Cloudflare Access protects the site, add a bypass (or a service token) for the path `/mcp`; the connector
   has its own token check.
4. Connect with the header `Authorization: Bearer <your token>`:
   - Claude Code: `claude mcp add --transport http gtm-suite https://gtm.assignx.com/mcp --header "Authorization: Bearer <token>"`
   - Claude Desktop / Antigravity bridge: `npx -y mcp-remote https://gtm.assignx.com/mcp --header "Authorization: Bearer <token>"`

To remove someone's access, delete their entry from `MCP_TOKENS` and restart the API.

## What it can do

| Area | Tools |
|---|---|
| Start of day | `today`, `inbox_summary`, `today_tasks`, `controls_status`, `company_profile`, `list_companies` |
| Any draft | `inbox_item_detail` (full text to copy), `edit_draft` |
| Jobs | `jobs_scan`, `jobs_list_found`, `jobs_draft_proposal`, `jobs_list_proposals` |
| Communities | `communities_find_threads`, `communities_list_threads`, `communities_draft_reply`, `communities_list_replies` |
| Content | `content_find_trending`, `content_list_topics`, `content_rank_topics`, `content_weekly_plan`, `content_write_script`, `content_write_post`, `content_list_scheduled` |
| Outbound | `outbound_list_leads`, `outbound_campaign_status`, `outbound_list_replies`, `outbound_check_replies` |
| Needs your OK | `inbox_approve`, `inbox_reject`, `mark_reply_posted`, `pause_workflow`, `resume_workflow`, `stop_all_sending`, `resume_sending`, then `confirm_action` / `cancel_action` |

The same tools power the assistant inside the portal (bottom-right button).

Only the four main pillars are shown. For the assistant and the connector this is the
`VISIBLE_PILLARS=jobs,content,communities,outbound` setting; in the portal menu it is the `hidden` flag in
`dashboard/web/src/lib/navigation.ts`. Tenders, local shops and partners, deals and cash flow stay in the code
and can be switched back on in both places.
