# Usage report

## Final full-dataset run (the one that produced `output.csv`)

| Item | Value |
|---|---|
| Model calls | 0 |
| Input / output tokens | 0 / 0 |
| Average tokens per request | 0 |
| Estimated API cost, total and per request | 0 |
| Requests | 250 |
| Runtime | under 1 second on 2 CPU cores |

## One-off model use before the run

The 16 evidence images were read once by Claude (model ID `claude-sonnet-5-5`)
during an interactive development session. The amounts are stored in
`agent/image_cache.json`, keyed by the SHA-256 of each image. That session was
not metered per image, so no token or cost figure is given for it.

The same session was used to design and write the code. The API path in
`agent/vision.py` for new images has not been run against the live API.
