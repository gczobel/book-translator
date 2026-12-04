# Real-model smoke run

Tests use stand-in adapters, so they cannot show how a stage behaves with the real model, the plan
window or the clock. Before closing a ticket that changes a stage, the run, a backend or the
review levels, run one small book through the real backend hands-off and read the log.

1. Make a workspace from a short test EPUB (one chapter is enough), with made-up content only:
   `uv run book-translator init SMALL.epub --workspace /tmp/smoke-ws --yes`
2. `uv run book-translator run /tmp/smoke-ws --review none --backend claude-code --pause-at 90`
3. Read `/tmp/smoke-ws/logs/run.log`: every stage reached `done`, nothing stopped early, and a
   pause (if any) says when it resumes.
4. `uv run book-translator export /tmp/smoke-ws`, then read `report.md` under "Needs a human".

Say in the pull request what you ran and saw. Never run a copyrighted book for this.
