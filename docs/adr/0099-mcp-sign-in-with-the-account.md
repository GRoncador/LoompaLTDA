# ADR-0099 — A remote MCP server can take the founder's sign-in instead of a key

Date: 2026-12-09 · Status: accepted · Founder's request (Gustavo, 09/12), Tavily first.

## Context

- The Analyst reaches Tavily through its remote MCP server (ADR-0009), with a key pasted by the
  founder.
- Tavily's MCP server also takes OAuth (its docs, read 09/12): the account's sign-in in the
  browser, no key to copy. The MCP SDK (2.2) has the client side: discovery, dynamic client
  registration, PKCE, refresh (`OAuthClientProvider`).
- Not more reliable than a key (the same service behind it, plus a token that expires); fewer
  steps for the founder.

## Decision

1. `loompa mcp login <server>` (default `tavily`), and the Tavily line of the keys list
   (1 = sign in, the default; 2 = paste a key), open the sign-in page; the browser comes back to a
   one-shot listener on `127.0.0.1:8799/callback` (fixed: the registered client names it as its
   only redirect). Checked against the real server on 09/12: discovery, registration and the
   authorization address (`offline_access`, so a refresh token comes back).
2. Tokens and the registered client go to the hub, `~/.loompa/oauth/<host>.json`, mode 0600: one
   login for every factory, never in a factory or in git. `loompa mcp logout` forgets it;
   `loompa mcp status` says how each remote server connects.
3. A key still wins. With no key and a login, `McpHub` connects with the SDK's provider and no
   handlers: an agent run uses and refreshes the login and never opens a browser. The stored
   expiry is given back to the SDK on load (it only knows it for a token it received itself), so
   a stale token is refreshed instead of sent and refused. A login expired for good leaves the
   server unavailable with the command that renews it.
4. The services checklist, `loompa doctor` and the Tavily connection test count the login as
   the key.

## Not done

- The dashboard's settings do not offer the sign-in yet (terminal only).
- Two processes refreshing the same login at once may race on the file; the last write wins.
