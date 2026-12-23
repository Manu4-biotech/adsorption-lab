# Database

PostgreSQL, 35 tables including Alembic's version table. Definitions: `backend/app/models.py`. Migrations: `backend/migrations/`.

| Group | Tables |
|---|---|
| People | organizations, users, projects, project_members |
| Materials | pollutants, adsorbents, adsorbent_batches, samples |
| Experiments | experiments, experiment_conditions, experiment_revisions |
| Raw data | uploaded_files, file_blobs, data_imports, measurements |
| Results | calibration_curves, calculations |
| Literature | papers, paper_pages, literature_values |
| Characterization | characterizations |
| Machine learning | ml_datasets, training_runs, ml_models, predictions, validation_experiments |
| Notebook and planning | notebook_entries, notebook_revisions, calendar_items, chemical_inventory |
| Output and operations | reports, assistant_messages, notifications, audit_logs |

## Rules

- **Project isolation.** Every project row carries `project_id`. Each request checks membership, and links between records are checked to stay inside the project.
- **Raw data is append-only.** A correction inserts a new measurement and points the old one to it through `superseded_by`, with a reason.
- **Data types never mix.** `measurements.label` is experimental, literature or simulated. Predictions have their own table.
- **Reproducibility.** `calculations` stores inputs, outputs, algorithm version, assumptions, warnings, the measurement IDs used and a hash of them.
- **Datasets are versioned.** Adding a validated result creates a new version that a project owner must approve.
- **Files.** Stored under random names with a SHA-256 hash, which is checked before datasets and models are loaded.

After changing `models.py`: `alembic revision --autogenerate -m "what changed"`, read the generated file, then `alembic upgrade head`.
