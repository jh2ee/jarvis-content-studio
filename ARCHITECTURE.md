# Architecture

## Principle

The manuscript JSON is the single source of truth. An agent drafts it,
a human edits it on the same page, quality gates validate it, and
renderers turn it into publishable files. Nothing is posted automatically;
a human approves every publication.

## Components

| Path | Role |
|---|---|
| `studio/server.py` | Local stdlib-only HTTP server: project APIs, agent draft generation, save-time gate warnings, render/align/cut-candidate jobs |
| `studio/editor.html` | One-page editor: agent panel + manual timeline/page editing, undo/redo, autosave recovery, shortcuts |
| `studio/index.html` | Studio shell with sidebar (dashboard, cards, reels, editor, templates, docs, gallery) |
| `framework-v3/` | Card-news renderer (Python + Pillow, 1080x1350, supersampled) with layout gate |
| `reels-pipeline/` | Remotion reels pipeline: karaoke captions, transitions, synthesized SFX/BGM, voice, loudness finishing |

## Flow

1. Requirement analysis: kind, account, topic, requirements, discussion
   notes, and a reference structure sequence go into the agent panel.
2. Draft: template/rule-based generation lands on the same canvas/timeline
   the human edits (no separate review screen).
3. Manual edit: reorder, resize, split, duplicate, transitions, SFX cues.
4. Save: atomic write with timestamped backups (last 10). Save-time gate
   warnings surface missing images/sources/CTA material immediately;
   saving is never blocked, rendering is.
5. Validate: source/CTA/slop gates block rendering until fixed.
6. Render: cards via Pillow; reels via Remotion, then -14 LUFS loudness
   finishing. Renders write to temp files and replace outputs only on
   success, so a failed render keeps the last good file.
7. Optional hand-off: CapCut draft export for manual fine-tuning.

## Quality gates

- Every scene needs subject imagery; typography-only scenes fail.
- Claims need a source and check date; CTA needs prepared material.
- Generated imagery is capped and labeled; real captures preferred.
- Audio finishes at -14 LUFS / true peak <= -1.0 dBTP.

## Evaluation

Expertise and consumer-satisfaction rubrics (100 each) are scored only on
evidence: executed tests, measured loudness/alignment, rendered files.
Unverified items (e.g. real-device first-use test) hold the final score
instead of being estimated. See `studio/EVALUATION-95.md` in the working
tree for the sprint log.

## Security / privacy

- Secrets and personal identifiers live in `.env` (git-ignored);
  `.env.example` carries key names only.
- The studio server binds to localhost and must not be exposed to the
  internet without authenticated HTTPS in front of it.
