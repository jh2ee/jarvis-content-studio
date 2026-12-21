# Connect an agent to Jarvis Studio

The editor and agent clients act on the same saved projects. The optional
"local Codex" button generates a draft; MCP is the opposite direction: an
agent you already use calls Studio to make and edit a project. Neither mode
posts to any channel.

## Start and connect

After `bash scripts/setup.sh` from the repository root, start Studio:

```sh
conda run --no-capture-output --prefix ./.conda python studio/server.py
```

Open <http://localhost:8770/editor>. In another terminal from the repository root:

```sh
conda run --prefix ./.conda python -m pip install --only-binary=:all: -r studio/requirements-mcp.txt
codex mcp add jarvis-studio -- "$PWD/.conda/bin/python" "$PWD/studio/run_mcp.py"
```

For a different desktop client with local MCP stdio support, set the command
to the absolute path to `.conda/bin/python` and its first argument to the
absolute path to `studio/run_mcp.py`. An existing local agent's authentication
stays with that agent. No API key or user credential is stored in Studio.

## Workflow

- `list_projects` → `read_project` returns the document, revision, and editor link.
- `create_project` names a new card/reel from an Agent-authored manuscript; it
  cannot replace an existing project.
- `edit_project` accepts up to 30 edits. Read again if the revision conflicts.
  Example edits: `[{"index":1,"caption":"새 자막","transition":"slide"}]` for a
  reel, or `[{"index":0,"headline":"새 제목","body":"본문"}]` for a card.
  Index 0 means the first scene or slide. A voiced scene can't be shortened or
  have its subtitle rewritten without a corresponding voice/word alignment edit.
- `import_image` takes explicit PNG/JPEG bytes (base64, at most 8 MiB), not a
  URL or a path. Attach the resulting ID to an eligible reel scene with
  `asset_id`, `asset_kind`, and `asset_rights`. Use `generated` for AI images;
  it triggers the existing AI-media cap and visual label. Enter rights only
  when known. To place a generated illustration on a card, also provide
  `asset_tags` that describe the image; the project records its rights,
  attaches an AI label, and preserves evidence and source gates. Existing
  capture/evidence slots cannot be replaced by generated art. The preview is
  a draft, not a certificate of visual inspection.
- Structural edits ride in the same `edit_project` list and revision check:
  `{"op":"add","index":1,"item":{"caption":"새 장면","dur":3}}` (omit `index`
  to append; card items are `headline`/`body`/`type`), `{"op":"delete","index":1}`,
  `{"op":"move","from":2,"to":0}`, `{"op":"duplicate","index":1}`. A duplicate
  drops voice/word alignment and visual-inspection proof from the copy, new
  card rows are created in the renderer schema (`title`/`items`,
  `left`/`right`/`verdict`, or `formula`/`result`/`bars`) with explicit
  확인 필요 placeholders — no invented figures — and cannot carry images,
  voice, or evidence claims, and the last remaining
  scene/slide cannot be deleted. The CLI takes the same edit list from a JSON
  file: `python -m studio.studioctl edit reel <name> <revision> edits.json`.
- `validate_project`, `render_project`, `job_status` validate and export saved
  reels. Open/render cards using Studio. No upload or publishing tool is exposed.

The same commands are available from `python -m studio.studioctl --help` in
the project environment. The CLI's `import-image ./image.png` transfers an
explicitly chosen local file without pasting base64 into an agent prompt.

## Remote clients

The endpoint stays bound to loopback. Slack and cloud agents can't reach
a Mac's `localhost` directly. Do not expose or forward the Studio port.
Local links only open on the Mac running Studio.

Instead, run the outbound runner on the Mac. It polls an approved local
inbox directory (e.g. a synced folder you control) and applies only
structured edit jobs through loopback Studio:

```sh
conda run --no-capture-output --prefix ./.conda python -m studio.remote_runner \
  --inbox ~/jarvis-jobs/inbox --receipts ~/jarvis-jobs/receipts \
  --allow reel:demo --interval 10
```

A job file is data, never a command — exactly
`{"job_id", "kind", "name", "revision", "edits"}`. Shell, render and
publish fields are rejected, projects must be allowlisted, the expected
revision must still match, and each `job_id` is applied at most once.
Success is the receipt JSON in the receipts folder carrying the applied
revision; a Slack message alone is never executed and never counts as
success. Render/publish stay local, owner-approved actions.

Transient failures (Studio down, timeout, HTTP 5xx) do not terminally
fail a job: the runner keeps a `<job_id>.attempt.json` record with
backoff and retries after Studio recovers. If a response is lost after
applying, the runner recovers the applied revision from Studio's job
ledger (`GET /api/tools/job-result?job_id=...`, recorded prepared →
applied around the manuscript save) instead of editing twice. Only
permanent failures (bad edit, revision conflict, other 4xx) write a
terminal `failed` receipt. A 409 carrying `pending_job_id` (an earlier
job for the project is still prepared/unsettled) is retryable and backs
off instead of terminally failing; only a plain revision-conflict 409
is terminal. If a prepared job's runner never returns, manual saving
stays blocked until the owner cancels that job in the editor UI —
cancellation is accepted only while the manuscript confirms the job
never applied, and the cancelled `job_id` is tombstoned so a later
resend is rejected (`cancelled` receipt), never applied.

The inbox is a local directory only. How an approved job file reaches
that inbox from Slack/cloud (the delivery path and who may write it)
is a separate, owner-decided step; until it exists, Slack-to-Mac
remote editing is not complete and must not be reported as such.

If setup or an agent call fails on the Mac, run the doctor and paste its
JSON into the report (it contains tool paths/versions and a Codex
logged-in yes/no only, no account details):

```sh
python3 studio/doctor.py
```
