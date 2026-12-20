# Examples

`demo.json` is a public dummy manuscript so the public source builds and renders.
Real manuscripts, captures and account data are private and are not committed
to this repository.

## Fresh-clone setup and render

```bash
cd reels-pipeline
npm install
python3 scripts/make_sfx.py   # synthesizes public/sfx/*.wav + BGM (needs numpy)
python3 scripts/validate.py examples/demo.json
npx remotion render src/index.ts demo out/demo.mp4
```

Verified 2026-12-20 from a clean source copy (existing node_modules reused;
a from-scratch dependency install is not yet verified): gate PASS (3 scenes, 10.0s),
render produced a 10.0s MP4. Fonts under `public/fonts/` are not committed;
without them the renderer falls back to system fonts (404s in the log are
expected). Drop Pretendard / JetBrains Mono files there for the intended look.

## Your own manuscript

Add a JSON file in this folder using the same shape
(`id`, `account`, `theme`, `scenes[]`), register a composition in
`src/Root.tsx`, then run the validation gate before rendering.
