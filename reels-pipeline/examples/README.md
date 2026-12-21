# Examples

`demo.json` is a public dummy manuscript so the public source builds and renders.
Real manuscripts, captures and account data are private and are not committed
to this repository.

## Fresh-clone setup and render

From the repository root, follow [environment setup](../../ENVIRONMENT.md):

```bash
bash scripts/setup.sh --render
```

Verified 2026-12-20 from a clean source copy (existing node_modules reused;
a from-scratch dependency install is not yet verified): gate PASS (3 scenes, 10.0s),
render produced a 10.0s MP4. The renderer fonts are committed under
`public/fonts/` (Pretendard 1.309 and JetBrains Mono 2.211, both SIL
OFL 1.1; provenance and checksums in `public/fonts/README.md`), so a
fresh clone renders with the intended typefaces and no font 404s.

## Your own manuscript

Add a JSON file in this folder using the same shape
(`id`, `account`, `theme`, `scenes[]`), register a composition in
`src/Root.tsx`, then run the validation gate before rendering.
