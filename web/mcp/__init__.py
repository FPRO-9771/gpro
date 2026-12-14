"""GPRO for Claude: the Model Context Protocol endpoint at /mcp.

- `protocol.py`: the few JSON-RPC messages a tools-only server answers. The
  tools are the ops on the MCP allow list (web/ops); none is written here.

- `oauth.py`: GPRO as the small OAuth server an AI app signs someone in through

The routes are `web/routes/mcp.py` (the endpoint) and `web/routes/oauth.py`.
See docs/architecture/README-MCP.md.
"""
