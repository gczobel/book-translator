# Keeping test-book content out of the public repository

A check blocks names from the private deny-list in commits, issues and pull requests.

- **Deny-list**: one name per line (title, characters, places, invented terms) in
  `~/.config/book-translator/private-names.txt`, outside the repository. Lines starting with `#`
  are comments. Matching is whole-word and case-insensitive.
- **Local hooks**: `git config core.hooksPath .githooks` turns on `pre-commit` (staged files) and
  `commit-msg` (the message). Each is skipped when the deny-list file is missing.
- **CI**: the same check runs in the `lint` job on the PR title, body and changed files, reading the
  deny-list from the repository secret `PRIVATE_NAMES`. It is skipped when the secret is not set,
  for example on a fork.
- **Output**: only `file:line`, never the name, because CI logs are public.
- **Issues**: before opening one with `gh`, run
  `PYTHONPATH=.github/scripts python3 -m privacy --text "<title and body>" --label issue`.

Code lives in `.github/scripts/privacy/`.
