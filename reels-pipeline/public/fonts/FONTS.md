# Bundled fonts

These are the exact files `src/Reel.tsx` loads via
`staticFile('fonts/...')`. They are committed so a fresh clone renders
with the designated fonts instead of 404s and a system-font fallback
(a fallback that merely removes the error is not font reproduction).
Do not subset or rename them without re-checking the Reserved Font
Name conditions and Hangul/digit/symbol coverage below.

| File | Version (font metadata) | Source | SHA-256 |
| --- | --- | --- | --- |
| `Pretendard-Black.otf` | Pretendard Black, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, static OTF set in archive | `94628b0bcea8936b6e5c30d98d685eb9bbaffb0fe2ed255542ecc656c248e021` |
| `Pretendard-ExtraBold.otf` | Pretendard ExtraBold, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, static OTF set in archive | `c35fe941b7568d52a96010561540e47f9d3948dfde66ba25bc1908233e0a40cd` |
| `Pretendard-Bold.otf` | Pretendard Bold, Version 1.309 | official release https://github.com/orioncactus/pretendard/releases/tag/v1.3.9, archive https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip, static OTF set in archive | `2e91915fab54df71cc9598ebf608b2bdb54c6fe3c066ac61dff0bc44fca71cc7` |
| `JetBrainsMono-Bold.ttf` | JetBrains Mono Bold, Version 2.211 | official repository https://github.com/JetBrains/JetBrainsMono, releases https://github.com/JetBrains/JetBrainsMono/releases, in-archive path `fonts/ttf/JetBrainsMono-Bold.ttf` | `5e472948c96e2c6fe97df7c110dc3442a1cc82ab61c974d7a92ca8afd7845fc9` |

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
The SHA-256 values above identify the bundled files; comparing them
against the official upstream archives is part of that verification.
