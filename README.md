# jarvis-content-studio

Agent-operated card-news and short-form video editing studio.

- `studio/` - local web studio and unified editor (agent draft + manual editing on one page)
- `reels-pipeline/` - Remotion-based reels pipeline (captions, transitions, sound, voice)
- `framework-v3/` - card-news rendering framework

## Run

```bash
cd studio && python3 server.py  # http://localhost:8770
```

## Docs

- `ARCHITECTURE.md` - components, flow, quality gates
- `CONTRIBUTING.md` - commit format (Conventional Commits) and PR evidence rules

## Status

Sprint-based development toward an evidence-scored quality bar
(expertise / consumer satisfaction). Draft generation is template/rule
based; sentence quality is finished manually. Nothing is auto-posted.

## License

MIT. Third-party components keep their own licenses (e.g. Remotion, fonts).
