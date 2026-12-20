# Contributing

## Commit messages — Conventional Commits

All commits follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>[optional scope]: <description>

[optional body]

[optional footer(s)]
```

- Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`,
  `build`, `ci`, `chore`, `revert`.
- Scope names the area, e.g. `feat(editor):`, `fix(reels):`, `docs(readme):`.
- Description is imperative, lowercase start, no trailing period.
- Breaking changes use `!` (`feat(api)!:`) or a `BREAKING CHANGE:` footer.
- Examples:
  - `fix(reels): ship dummy example so fresh clones build`
  - `feat(studio): add timeline drag reorder`
  - `docs(contributing): adopt conventional commits`

## Pull requests — cross review

- Every change lands through a pull request; no direct pushes to `main`.
- PR titles also follow Conventional Commits.
- Author and reviewer are different people/agents: the reviewer checks the
  diff, runs the validation gate, and leaves a verdict
  (approve / request changes) with evidence before merge.
- Never commit secrets, `.env` values, personal data, real manuscripts,
  captures, or rendered media. See `.gitignore` and `.env.example`.

## Reproducible environment

- If a change adds or alters tooling, dependencies or runtime versions, update the
  relevant environment files and [setup guide](ENVIRONMENT.md) in the same PR.
- Run setup from a fresh clone and record the OS, runtime versions, editor smoke
  checks, and whether the MP4 was actually rendered. Mark untested platforms.
