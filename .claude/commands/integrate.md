---
description: Wire in a connector, plugin or MCP server
argument-hint: "<name>"
---

Add `$ARGUMENTS` to `.mcp.json` (use `${ENV_VAR}` for secrets, never commit keys) and list it in `docs/PLUGINS.md`. These are development-time Claude Code integrations; the packaged exe must not depend on them.
