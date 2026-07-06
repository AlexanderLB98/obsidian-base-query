# obsidian-base-query

CLI tools to parse Obsidian Bases Views into plain text for it to be readable for agents. Run one Obsidian `.base` view from the command line:

```bash
base-query \
  --base "Templates/Bases/Project Management.base" \
  --view "All Project"
```

`--vault` defaults to `.` so you can run this from inside your vault.
If `--base` is omitted, the CLI looks for a single `.base` file under the vault root.

## Install

From this repo:

```bash
uv sync
uv run base-query --help
```

To install the `base-query` command on your PATH:

```bash
uv tool install --force --editable .
```

Re-run that install command after changing the CLI code.
