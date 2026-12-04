# Frontend — Campus Cafeteria Pre-order & Mobile Payment System

This folder holds the **CCS 3201 Group 3** frontend deliverable: the browser
prototype, its supporting UML diagrams, report, presentation, tests and the
integration notes for the Django backend in the rest of this repository.

| Path | What it is |
| --- | --- |
| [`api-client.js`](api-client.js) | JavaScript client for the **real Django backend** (`docs/API.md`). Handles JWTs, token refresh and errors. |
| [`prototype/`](prototype/) | Standalone HTML/CSS/JS prototype (student app + catering-manager console). Uses `localStorage`; no backend required. |
| [`diagrams/`](diagrams/) | Seven UML/PlantUML models. `src/` has the editable `.puml` files, `rendered/` has the PNGs used in the report and slides. |
| [`report/`](report/) | `CCS3201_Group3_Report.docx` (SRS, backlog, risks, test plan, effort estimate). |
| [`presentation/`](presentation/) | `Group3_Presentation.pptx`, `PRESENTATION_GUIDE.md` and 19 fallback screenshots. |
| [`testing/`](testing/) | Unit tests (`unit/order-core.test.js`) and `RELEASE_CHECKLIST.md` (ST-01..ST-03). |
| [`contribution-log/`](contribution-log/) | Per-member contribution log (signatures collected on the printed copy). |
| `tools/` | PlantUML renderer (`plantuml.jar`) for re-rendering the diagrams. Not committed (21.9 MB); download it from [plantuml.com](https://plantuml.com/download). |
| [`ADMIN_GUIDE.md`](ADMIN_GUIDE.md) | How to reach and use the catering-manager console in the prototype. |
| [`API_CONTRACT.md`](API_CONTRACT.md) | Original Member 1 → Member 2 interface proposal, with a status note reconciling it against the implemented API. |

## Run the prototype

Open `prototype/index.html` with VS Code **Live Server** (recommended) or any
static server, for example:

```bash
cd frontend/prototype
python3 -m http.server 5500
# then open http://127.0.0.1:5500
```

Demo student: `CT202/128904/25` / `demo1234`

Catering manager: `admin@must.ac.ke` / `admin1234` (typed into the normal sign-in
form — there is deliberately no admin button on the login screen).

## Run the unit tests

From the repository root:

```bash
node --test frontend/testing/unit/order-core.test.js
```

Expected: `tests 12`, `pass 12`, `fail 0`. The test file requires
`frontend/prototype/js/core.js`, so keep the `prototype/` and `testing/`
folders together.

## How the prototype relates to the backend

- `prototype/` is the **finished, self-contained demo** used for the presentation.
  Its payment gateways (`PaymentFacade` in `prototype/js/app.js`) are mocks and
  its data lives in `localStorage`.
- The live backend contract is [`../docs/API.md`](../docs/API.md); use
  [`api-client.js`](api-client.js) to call it. The older
  [`API_CONTRACT.md`](API_CONTRACT.md) is kept as the assignment artefact and
  carries a status note explaining where the implemented API supersedes it.

## De-duplication note

The seven PNGs originally supplied under `report/figures/` are byte-identical to
`diagrams/rendered/`. They are stored once, in `diagrams/rendered/`, and
`report/figures/README.md` points to them. The `.docx` embeds its own copies, so
the report still renders correctly.
