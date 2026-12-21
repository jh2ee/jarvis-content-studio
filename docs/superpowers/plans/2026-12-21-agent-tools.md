# Local agent editing

Keep the Studio as the authority for saved projects. Share its local HTTP client across CLI and stdio MCP; do not expose the Studio on the network.

1. Test a real HTTP Studio in a temporary project root. Require exact loopback origin and JSON on writes. Add revision checks for browser and agent saves.
2. Add typed, atomic edits for card text and reel captions, timing, transitions and image placement. Import only explicitly supplied PNG/JPEG bytes; store normalized images under an opaque ID and preserve generated-media policy.
3. Expose list/read/create/edit/import/validate/render/job status through the CLI and MCP. Test MCP initialize, discovery and tool calls over stdio. Document client setup and the boundary for external messengers.
