# Renderer fonts

These are the unmodified upstream font files `src/Reel.tsx` loads through
`staticFile('fonts/...')`. They are committed so a fresh clone renders with
the intended typefaces instead of logging font 404s and falling back to
system fonts. No subsetting or other modification was applied.

| File | Family / version | License | SHA-256 |
| --- | --- | --- | --- |
| `Pretendard-Black.otf` | Pretendard Black, Version 1.309 | SIL OFL 1.1, Reserved Font Name: Pretendard | `94628b0bcea8936b6e5c30d98d685eb9bbaffb0fe2ed255542ecc656c248e021` |
| `Pretendard-ExtraBold.otf` | Pretendard ExtraBold, Version 1.309 | SIL OFL 1.1, Reserved Font Name: Pretendard | `c35fe941b7568d52a96010561540e47f9d3948dfde66ba25bc1908233e0a40cd` |
| `Pretendard-Bold.otf` | Pretendard, Version 1.309 | SIL OFL 1.1, Reserved Font Name: Pretendard | `2e91915fab54df71cc9598ebf608b2bdb54c6fe3c066ac61dff0bc44fca71cc7` |
| `JetBrainsMono-Bold.ttf` | JetBrains Mono, Version 2.211 | SIL OFL 1.1 | `5e472948c96e2c6fe97df7c110dc3442a1cc82ab61c974d7a92ca8afd7845fc9` |

Full license texts: `LICENSE-Pretendard.txt`, `LICENSE-JetBrainsMono.txt`.
Pretendard carries the Korean captions. JetBrains Mono has no Hangul
glyphs and is used only for numbers and code-style text.
