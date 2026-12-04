# Commit signing

- Last verified: 2026-12-04
- Docs to watch: https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification

Commits on branches need no signature, so no actor needs a signing key or a local git setup. `main` changes only through squash merges. GitHub makes and signs each squash commit, so every commit on `main` shows Verified. Rebase-merge stays off, because GitHub can't sign it.

The retired setup (per-actor SSH signing keys, `SSH_SIGNING_KEY_BASE64`, `scripts/agent-preflight.sh`) is gone. Delete the `cursor` and `grokbot` Signing Keys at https://github.com/settings/keys and the `SSH_SIGNING_KEY_BASE64` secret once nothing uses them.
