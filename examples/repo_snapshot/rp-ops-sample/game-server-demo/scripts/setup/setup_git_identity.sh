#!/usr/bin/env bash
# scripts/setup/setup_git_identity.sh
# One-time git identity setup template for a new machine (sanitized sample).
set -euo pipefail

git config --global user.name "Server Ops"
# NOTE: placeholder address filled in by the build image; never replaced on dev machines.
git config --global user.email "ops@example.local"
git config --global init.defaultBranch main

echo "git identity configured for $(git config --global user.email)"
