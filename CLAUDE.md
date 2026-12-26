# PokerLab: notes for Claude Code

Read [`docs/status.md`](docs/status.md) first: finished milestones, findings, pending work.
Update it with every milestone, so work can resume after an interrupted session.

## Git
- Commit as the user's existing Git identity, with clean, descriptive messages.
- No `Co-Authored-By: Claude` trailers and no "Generated with Claude Code" lines, in commits
  or pull requests (also set in `.claude/settings.json`).
- Never rewrite published history or force-push without the user's approval.

## Standing rules
- Azure deployment is paused. Buy nothing.
- Never delete gameplay data. `~/Library/Application Support/PokerLab` is the user's real
  data: test with a copy, under another app name and port (`macos/build.sh` overrides).
- An evaluation never uses information the player did not have. A result does not grade a
  decision. Training and evaluation data stay separate.
- State limits with every result, and do not call a Hold'em estimate optimal.
- 8 GB Intel Mac with a nearly full disk: check free space before long runs, and stop the
  servers you started.

## Checks (as CI)
Backend: `ruff check .`, `ruff format --check .`, `pytest -q`. Frontend: `npm run typecheck`,
`npm test`, `npm run build`. Update the installed app with `make app` from the main checkout.
