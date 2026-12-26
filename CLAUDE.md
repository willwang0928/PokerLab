# PokerLab: notes for Claude Code

Read [`docs/status.md`](docs/status.md) first: finished milestones, findings, pending work.
Update it with every milestone, so work can resume after an interrupted session.

## Git
- Commit as the user's existing Git identity, with clean, descriptive messages.
- No `Co-Authored-By: Claude` trailers and no "Generated with Claude Code" lines, in commits
  or pull requests (also set in `.claude/settings.json`).
- Never rewrite published history or force-push without the user's approval.
- Milestone pull requests may be merged once verified and green in CI (approved 2026-12-26).
  Ask first for destructive changes, irreversible migrations (including a database schema
  that older versions cannot open) and major architectural changes.

## Priorities (2026-12-26)
- Texas Hold'em is the flagship. Presentation and stronger, measured opponents come first,
  then persistent player modelling and coaching.
- Keep the Kuhn mode and the CFR module, but add no further variants (Leduc included) or
  large solvers until the user says the core game is strong enough.
- A stronger opponent is one that measures stronger in the Simulation Lab.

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
