# jarvis-content-studio

Agent-operated card-news and short-form video editing studio.

- `studio/` - local web studio and unified editor (agent draft + manual editing on one page)
- `reels-pipeline/` - Remotion-based reels pipeline (captions, transitions, sound, voice)
- `framework-v3/` - card-news rendering framework

## Run

For a fresh install on macOS or Linux, see [Environment setup](ENVIRONMENT.md).

```bash
bash scripts/setup.sh && \
  conda run --no-capture-output --prefix ./.conda python studio/server.py  # http://localhost:8770
```

## License

MIT. Third-party components keep their own licenses (e.g. Remotion, fonts).
