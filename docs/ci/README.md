# macOS arm64 verification workflow (ready to activate)

`macos-arm64-verify.yml` in this directory is a complete GitHub Actions
workflow that verifies the PR #10 stack (687987d) on a free `macos-15`
arm64 runner with dummy data only: fresh checkout -> Conda/Node 24/FFmpeg
-> `setup.sh` (without `--render`) -> Studio dummy reel create -> CLI
Korean caption edit -> reopen -> MCP read/validate -> Studio MP4 export
with ffprobe evidence. `setup.sh --render` demo output is explicitly not
claimed as E2E evidence.

It lives here because the automation token used to prepare it lacks the
fine-grained PAT **Workflows** permission: creating a tree containing
`.github/workflows/macos-arm64-verify.yml` returned
`403 Resource not accessible by personal access token`, while the same
blob under a non-workflow path succeeded.

To activate, move the file to `.github/workflows/macos-arm64-verify.yml`
on branch `ci/macos15-arm64-verify` (GitHub web UI rename is enough).
The push trigger for that branch will start the run. No secrets or
personal media are used; nothing is merged or published. Even a green
run leaves logged-in Codex, Slack -> lee's Mac, and CapCut on a real
device unverified.
