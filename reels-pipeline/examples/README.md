# Examples

`demo.json` is a public dummy manuscript so a fresh clone builds and the
validation gate can run. Real manuscripts, captures and account data are
private and are not committed to this repository.

Add your own manuscript in this folder using the same shape
(`id`, `account`, `theme`, `scenes[]`), register a composition in
`src/Root.tsx`, then run:

```bash
python3 scripts/validate.py examples/demo.json
```
