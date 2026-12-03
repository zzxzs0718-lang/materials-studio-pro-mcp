# Security

## Reporting

Open a private security advisory through GitHub
("Security" tab -> "Report a vulnerability") rather than a public issue.

## What this server can do

`material_studio_run_script` executes arbitrary Perl inside a Materials Studio
process with your user's privileges. Treat the server as equivalent to a local
shell:

- only connect MCP clients you would let run commands on the machine;
- keep `MATERIAL_STUDIO_WORKSPACE` pointed at a scratch directory;
- do not expose the stdio transport over a network socket.

`material_studio_fetch_cif` is restricted to https, an allowlist of hosts,
re-checked redirects, and a streaming byte cap. `material_studio_workspace_read`
and `material_studio_workspace_list` reject paths that resolve outside the
workspace root, including symlinks and Windows junctions.
