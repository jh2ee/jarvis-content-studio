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
render produced a 10.0s MP4. The designated fonts (Pretendard
Black/ExtraBold/Bold, JetBrains Mono Bold) are committed under
`public/fonts/` with OFL 1.1 licenses and provenance in
`public/fonts/FONTS.md`. Fonts are included; clean-clone Mac render
verification (font 404 count 0, designated typefaces loaded) is still
pending, so do not treat bundling alone as render-verified.

## Your own manuscript

Add a JSON file in this folder using the same shape
(`id`, `account`, `theme`, `scenes[]`), register a composition in
`src/Root.tsx`, then run the validation gate before rendering.
