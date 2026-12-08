# PhotoAKAD

Retouche photo en lot façon Evoto : interface Angular, moteur Python (FastAPI) qui tourne sur le Mac.
Cahier des charges : [CAHIER_DES_CHARGES.md](CAHIER_DES_CHARGES.md). Avancement : [docs/PHASE1.md](docs/PHASE1.md).

## Lancer l'app

Prérequis : [uv](https://docs.astral.sh/uv/) et Node 22+.

```bash
cd frontend && npm install && npx ng build && cd ..
```

```bash
cd backend && uv run photoakad
```

Puis ouvrir <http://127.0.0.1:8765>. La bibliothèque (catalogue, réglages JSON, cache, presets) est rangée dans
`~/Pictures/PhotoAKAD`, ou dans le dossier donné par la variable `PHOTOAKAD_HOME`. Les originaux ne sont jamais modifiés.

Pour développer l'interface avec rechargement à chaud : lancer le serveur comme ci-dessus, puis
`cd frontend && npx ng serve` (port 4300, l'API est relayée vers 8765).

## Tests

```bash
cd backend && uv run pytest
```

```bash
cd frontend && npm test
```

```bash
cd frontend && npm run e2e
```

## Organisation

- `backend/src/photoakad/` — décodage (JPEG, PNG 16 bits, HEIC, RAW), chaîne de rendu, catalogue SQLite, presets, export, API.
- `frontend/src/app/` — bibliothèque, éditeur (aperçu fidèle, avant/après, recadrage), presets, synchro, export.
- `demo/` (hors git) — copies des photos de démo, bibliothèque de démo, exports et captures.
