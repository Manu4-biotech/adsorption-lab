# API

Interactive documentation: `/api/docs` on the running server. Machine-readable: [openapi.json](openapi.json).

- Sign in with `POST /api/auth/login`; the server sets an HTTP-only session cookie.
- Every request that changes something needs the header `X-Requested-With: adsorption-lab`.
- Errors return `{"detail": "message"}`. A project you cannot open returns 404, not 403.

## Adsorbents

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/adsorbents` | List  |
| POST | `/api/projects/{pid}/adsorbents` | Create |
| GET | `/api/projects/{pid}/adsorbents/{id}` | Get |
| PATCH | `/api/projects/{pid}/adsorbents/{id}` | Update |
| DELETE | `/api/projects/{pid}/adsorbents/{id}` | Remove |

## Analysis

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/science/calculators` | Calculator Specs |
| GET | `/api/science/models` | Models |
| GET | `/api/science/units` | Unit List |
| POST | `/api/science/convert` | Convert |
| POST | `/api/projects/{pid}/calculate/{cid}` | Calculate |
| GET | `/api/projects/{pid}/calculations` | History |
| GET | `/api/projects/{pid}/calculations/{id}` | One |
| GET | `/api/projects/{pid}/calculations/{id}/figure` | Figure |
| GET | `/api/projects/{pid}/calibrations` | Calibrations |
| POST | `/api/projects/{pid}/calibrations` | Add Calibration |
| POST | `/api/projects/{pid}/calibrations/{id}/read` | Read Absorbance |
| POST | `/api/projects/{pid}/analysis/isotherm` | Isotherm |
| POST | `/api/projects/{pid}/analysis/kinetics` | Kinetic |
| POST | `/api/projects/{pid}/analysis/thermodynamics` | Thermo |
| GET | `/api/projects/{pid}/analysis/kd-by-temperature` | Kd Table |
| POST | `/api/projects/{pid}/analysis/statistics` | Stats |
| POST | `/api/projects/{pid}/analysis/rsm` | Rsm |
| GET | `/api/projects/{pid}/materials/comparison` | Comparison |
| POST | `/api/projects/{pid}/materials/rank` | Rank |
| POST | `/api/projects/{pid}/analysis/treatment` | Treatment |
| POST | `/api/projects/{pid}/analysis/cost` | Cost |

## Auth

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Register |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/auth/me` | Me |
| PATCH | `/api/auth/me` | Update Me |
| POST | `/api/auth/password` | Change Password |
| GET | `/api/admin/users` | Users |
| PATCH | `/api/admin/users/{id}` | Set User |

## Batches

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/batches` | List  |
| POST | `/api/projects/{pid}/batches` | Create |
| GET | `/api/projects/{pid}/batches/{id}` | Get |
| PATCH | `/api/projects/{pid}/batches/{id}` | Update |
| DELETE | `/api/projects/{pid}/batches/{id}` | Remove |

## Calendar

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/calendar` | List  |
| POST | `/api/projects/{pid}/calendar` | Create |
| GET | `/api/projects/{pid}/calendar/{id}` | Get |
| PATCH | `/api/projects/{pid}/calendar/{id}` | Update |
| DELETE | `/api/projects/{pid}/calendar/{id}` | Remove |

## Characterizations

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/characterizations` | List  |
| POST | `/api/projects/{pid}/characterizations` | Create |
| GET | `/api/projects/{pid}/characterizations/{id}` | Get |
| PATCH | `/api/projects/{pid}/characterizations/{id}` | Update |
| DELETE | `/api/projects/{pid}/characterizations/{id}` | Remove |

## Experiments

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/experiments` | List  |
| POST | `/api/projects/{pid}/experiments` | Create |
| GET | `/api/projects/{pid}/experiments/{id}` | Get |
| PUT | `/api/projects/{pid}/experiments/{id}` | Update |
| DELETE | `/api/projects/{pid}/experiments/{id}` | Remove |
| GET | `/api/projects/{pid}/experiments/{id}/history` | History |
| POST | `/api/projects/{pid}/experiments/{id}/copy` | Copy |
| POST | `/api/projects/{pid}/experiments/design/preview` | Design |
| POST | `/api/projects/{pid}/experiments/{id}/schedule` | Schedule |

## Files

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/files` | List  |
| POST | `/api/projects/{pid}/files` | Upload |
| GET | `/api/projects/{pid}/files/{id}/download` | Download |
| DELETE | `/api/projects/{pid}/files/{id}` | Remove |

## Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health |

## Imports

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/projects/{pid}/imports/preview` | Preview |
| GET | `/api/projects/{pid}/imports/{file_id}/sheet` | Sheet |
| POST | `/api/projects/{pid}/imports` | Run Import |

## Inventory

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/inventory` | List  |
| POST | `/api/projects/{pid}/inventory` | Create |
| GET | `/api/projects/{pid}/inventory/{id}` | Get |
| PATCH | `/api/projects/{pid}/inventory/{id}` | Update |
| DELETE | `/api/projects/{pid}/inventory/{id}` | Remove |

## Literature

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/projects/{pid}/papers/upload` | Upload |
| GET | `/api/projects/{pid}/papers/search` | Search |
| GET | `/api/projects/{pid}/papers/bibliography` | Bibliography |
| GET | `/api/projects/{pid}/papers/{id}/pages/{page}` | Page |
| POST | `/api/projects/{pid}/assistant` | Ask |
| GET | `/api/projects/{pid}/assistant` | Messages |
| GET | `/api/projects/{pid}/reports` | List Reports |
| POST | `/api/projects/{pid}/reports` | Build |
| PUT | `/api/projects/{pid}/reports/{id}` | Edit |
| DELETE | `/api/projects/{pid}/reports/{id}` | Drop |
| GET | `/api/projects/{pid}/reports/{id}/export` | Export |

## Literature-values

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/literature-values` | List  |
| POST | `/api/projects/{pid}/literature-values` | Create |
| GET | `/api/projects/{pid}/literature-values/{id}` | Get |
| PATCH | `/api/projects/{pid}/literature-values/{id}` | Update |
| DELETE | `/api/projects/{pid}/literature-values/{id}` | Remove |

## Machine learning

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/science/algorithms` | Algorithms |
| GET | `/api/projects/{pid}/ml/datasets` | Datasets |
| POST | `/api/projects/{pid}/ml/datasets/upload` | Upload |
| POST | `/api/projects/{pid}/ml/datasets/snapshot` | Snapshot |
| GET | `/api/projects/{pid}/ml/datasets/{id}/rows` | Rows |
| POST | `/api/projects/{pid}/ml/datasets/{id}/approve` | Approve |
| POST | `/api/projects/{pid}/ml/train` | Train |
| GET | `/api/projects/{pid}/ml/runs` | Runs |
| GET | `/api/projects/{pid}/ml/models` | Models |
| GET | `/api/projects/{pid}/ml/models/{id}/export` | Export Model |
| POST | `/api/projects/{pid}/ml/predict` | Predict |
| GET | `/api/projects/{pid}/ml/predictions` | Predictions |
| POST | `/api/projects/{pid}/ml/predictions/{id}/experiment` | Propose |
| POST | `/api/projects/{pid}/ml/predictions/{id}/validate` | Validate |
| GET | `/api/projects/{pid}/ml/validations` | Validations |
| POST | `/api/projects/{pid}/ml/validations/{id}/review` | Review |
| POST | `/api/projects/{pid}/ml/validations/{id}/add-to-dataset` | Add To Dataset |

## Measurements

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/measurements` | List  |
| POST | `/api/projects/{pid}/measurements` | Create |
| POST | `/api/projects/{pid}/measurements/{id}/correct` | Correct |
| GET | `/api/projects/{pid}/measurements/{id}/history` | History |
| GET | `/api/projects/{pid}/measurements/export` | Export |

## Notebook

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/notebook` | Entries |
| POST | `/api/projects/{pid}/notebook` | Add |
| PUT | `/api/projects/{pid}/notebook/{id}` | Revise |
| GET | `/api/projects/{pid}/notebook/{id}/history` | History |

## Papers

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/papers` | List  |
| POST | `/api/projects/{pid}/papers` | Create |
| GET | `/api/projects/{pid}/papers/{id}` | Get |
| PATCH | `/api/projects/{pid}/papers/{id}` | Update |
| DELETE | `/api/projects/{pid}/papers/{id}` | Remove |

## Pollutants

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/pollutants` | List  |
| POST | `/api/projects/{pid}/pollutants` | Create |
| GET | `/api/projects/{pid}/pollutants/{id}` | Get |
| PATCH | `/api/projects/{pid}/pollutants/{id}` | Update |
| DELETE | `/api/projects/{pid}/pollutants/{id}` | Remove |

## Projects

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create |
| GET | `/api/projects/{pid}` | Get |
| PATCH | `/api/projects/{pid}` | Update |
| POST | `/api/projects/{pid}/delete` | Delete |
| GET | `/api/projects/{pid}/members` | Members |
| POST | `/api/projects/{pid}/members` | Add Member |
| DELETE | `/api/projects/{pid}/members/{mid}` | Remove Member |
| GET | `/api/projects/{pid}/dashboard` | Dashboard |
| GET | `/api/projects/{pid}/search` | Search |
| GET | `/api/projects/{pid}/audit` | Audit Log |
| GET | `/api/notifications` | Notifications |
| POST | `/api/notifications/read` | Read All |

## Samples

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{pid}/samples` | List  |
| POST | `/api/projects/{pid}/samples` | Create |
| GET | `/api/projects/{pid}/samples/{id}` | Get |
| PATCH | `/api/projects/{pid}/samples/{id}` | Update |
| DELETE | `/api/projects/{pid}/samples/{id}` | Remove |
