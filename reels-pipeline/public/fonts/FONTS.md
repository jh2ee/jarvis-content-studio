# Bundled fonts

These are the exact files `src/Reel.tsx` loads via
`staticFile('fonts/...')`. They are committed so a fresh clone renders
with the designated fonts instead of 404s and a system-font fallback
(a fallback that merely removes the error is not font reproduction).
Do not subset or rename them without re-checking the Reserved Font
Name conditions and Hangul/digit/symbol coverage below.

| File | Version (font metadata) | Source | SHA-256 |
| --- | --- | --- | --- |
| `Pretendard-Black.otf` | Pretendard Black, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, in-repo path `packages/pretendard/dist/public/static/Pretendard-Black.otf` at tag v1.3.9 (git blob identical to bundled file) | `94628b0bcea8936b6e5c30d98d685eb9bbaffb0fe2ed255542ecc656c248e021` |
| `Pretendard-ExtraBold.otf` | Pretendard ExtraBold, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, in-repo path `packages/pretendard/dist/public/static/Pretendard-ExtraBold.otf` at tag v1.3.9 (git blob identical to bundled file) | `c35fe941b7568d52a96010561540e47f9d3948dfde66ba25bc1908233e0a40cd` |
| `Pretendard-Bold.otf` | Pretendard Bold, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, in-repo path `packages/pretendard/dist/public/static/Pretendard-Bold.otf` at tag v1.3.9 (git blob identical to bundled file) | `2e91915fab54df71cc9598ebf608b2bdb54c6fe3c066ac61dff0bc44fca71cc7` |
| `JetBrainsMono-Bold.ttf` | JetBrains Mono Bold, Version 2.211 | official repository https://github.com/JetBrains/JetBrainsMono pinned commit `bb91b14fbbf0c5295165d993983571b9e70eaca8` ("2.211"), path `fonts/ttf/JetBrainsMono-Bold.ttf` (unmodified upstream file, 165372 bytes) | `46fe456f11a4ebb5d8a621c033227dfd72a4783958e56f004057a7a3d884948e` |

Coverage checked 2026-12-22: each Pretendard weight carries the full
Hangul syllable block (11,172 syllables) plus digits and symbols, so
Korean captions render in Pretendard. JetBrains Mono Bold has no
Hangul glyphs; it is used only for digits/code, and Korean text must
stay on Pretendard.

## Licenses

Both families are licensed under the SIL Open Font License 1.1.
The full license text and copyright notices ship next to the fonts:

- Pretendard: `LICENSE-Pretendard.txt`
  (Copyright (c) 2021, Kil Hyung-jin, with Reserved Font Name
  'Pretendard'; see the file for the Source/Inter/M PLUS notices.)
- JetBrains Mono: `LICENSE-JetBrainsMono.txt`
  (Copyright 2020 The JetBrains Mono Project Authors.)

## Verification status

Bundling is not render verification. Clean-clone verification (render
log with font 404 count 0, designated typefaces actually loaded in the
render browser, Korean captions unclipped) is pending on Mac or Apple
Silicon macOS CI; a system-font fallback does not count as passing.
The SHA-256 values above identify the bundled files. Pretendard files
are git-blob identical to `packages/pretendard/dist/public/static/` at
tag v1.3.9 and JetBrains Mono Bold is the unmodified file at the pinned
upstream commit above (an earlier 57,732-byte subset with 229 cmap
entries was replaced; do not reintroduce a subset as the original).
