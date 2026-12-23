# HACKING — which commands do I need to run to do what

Layout: `bin/bosun` (entry point), `bosun/` (package: protocol, rollout, client, cli),
`tests/` (pytest, goldens, v0 baseline), `contrib/` (matrix bridge + example env), `docs/`.

- run the tests offline:      `make check`
- regenerate goldens:         `make goldens`   (from tests/v0, never from the package)
- v0 vs package equivalence:  `make equiv`     (fixture tree + real rollouts)
- live face, target-owned:    `make live-check` (never the runtime your room talks to)
- install the CLI:            `make install`   (pipx editable; pip --user fallback — PREFIX no longer applies)
- one test file:              `pytest tests/<file>.py -q`
- schema regeneration:        `codex app-server generate-json-schema --out <dir>` (docs/PROTOCOL.md)
- matrix bridge install:      contrib/matrix-helm/README.md

Exit codes and rendering discipline live in `bosun/cli`; protocol names in `bosun/protocol`;
the rollout file face in `bosun/rollout`. Change one, run `make check`, then `make equiv`.
