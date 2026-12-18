# Plugins and connectors (development-time)

These help *developing* ReelReanimate in Claude Code. The packaged exe does not use or require any of them, and nothing here adds Unity or Expo dependencies.

MCP servers are declared in `/.mcp.json` (secrets only via environment variables; `npx`-based ones need Node on the **developer** machine only):

| Server | Purpose | Env |
|---|---|---|
| playwright | drive/inspect the web studio UI | - |
| figma | design context for the UI | OAuth |
| huggingface | model/dataset lookup | `HF_TOKEN` |
| brightdata | page scraping for reference research | `BRIGHTDATA_API_TOKEN` |
| desktop-commander | local files/shell on the dev machine | - |
| mem0, mem | project memory | OAuth |
| 21st-magic | UI component inspiration | `TWENTYFIRST_API_KEY` |

Claude Code plugins (install from your marketplace with `/plugin`): Superpowers, Engineering, Setup Audit, claude-code-setup, Plugin Management, JointJS playground, Security Guidance, frontend-design, playground, 21st, Product Tracking, Product Management, Productivity, PDF Viewer, Finance, MemoryPlugin. Suggested uses: Superpowers (plan/debug/TDD), Engineering (review/architecture), Security Guidance (before each release), frontend-design + playwright (web studio), JointJS (pipeline/state-machine diagrams), PDF Viewer (docs), Productivity/Product Management (backlog and release notes). Marketplace identifiers differ per account, so they are not pinned in the repo.
