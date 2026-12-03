# Keeping test-book content out of the public repository

A check blocks names from the private deny-list in commits, issues and pull requests.

- **Deny-list**: one name per line (title, characters, places, invented terms) in
  `~/.config/book-translator/private-names.txt`, outside the repository. Lines starting with `#`
  are comments. Matching is whole-word and case-insensitive.
- **Local hooks**: `git config core.hooksPath .githooks` turns on `pre-commit` (staged files) and
  `commit-msg` (the message). Each is skipped when the deny-list file is missing.
- **CI**: the same check runs in the `lint` job on the PR title, body, commit messages and every tracked file, reading the
  deny-list from the repository secret `PRIVATE_NAMES`. It is skipped when the secret is not set,
  for example on a fork.
- **Output**: only `file:line`, never the name, because CI logs are public.
- **Issues**: before opening one with `gh`, run
  `PYTHONPATH=.github/scripts python3 -m privacy --text "<title and body>" --label issue`.

Code lives in `.github/scripts/privacy/`.

## Known limits

- **Branch names and issues** are not checked by automation; keep branch names generic, and run the command above before opening an issue.
- **Trust**: CI runs the check from the PR checkout and hands it the secret, so a PR that edits the
  check could print the list. The list holds only names, not a write credential, so this is accepted
  for this repository (ADR 0005 otherwise keeps untrusted code away from secrets). Move the check to
  a base-branch workflow if that ever stops being enough.
- **Fail-open**: with no deny-list (no file, no secret) the check skips with a note.
- **Hooks** only run after `git config core.hooksPath .githooks`.
