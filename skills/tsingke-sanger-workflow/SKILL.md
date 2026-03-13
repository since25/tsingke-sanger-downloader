---
name: tsingke-sanger-workflow
description: Use this skill when an agent needs to pull Tsingke Sanger sequencing tasks and results, especially for requests like downloading tasks by month, extracting ab1 files, building reaction-to-primer mappings, and preparing structured inputs for later EditR processing.
---

# Tsingke Sanger Workflow

Use this skill for the local project `tsingke-sanger-downloader`.

## When to use

- User wants to pull Tsingke Sanger tasks or results from `www.tsingke.com.cn`
- User asks for downloads by task ID, date range, or month
- User needs `ab1` extraction or `ab1 -> reaction -> primer` mapping
- User wants to prepare inputs for EditR, even if EditR execution is deferred

## Preconditions

- Work from the repository root
- Use Python `3.11`
- Activate `.venv` before running commands
- Ensure `config.yaml` contains valid `auth.cookie` and `auth.bearer_token`

## Primary commands

```bash
. .venv/bin/activate
python -m app.main run-month <YYYY-MM>
python -m app.main submit-month <YYYY-MM>
python -m app.main run-pipeline <YYYY-MM>
python -m app.main list
python -m app.main list --month <YYYY-MM>
python -m app.main detail <task_id>
python -m app.main download <task_id>
python -m app.main download-batch <task_id> <task_id> ...
python -m app.main download-month <YYYY-MM>
python -m app.main analyze <task_id> --run
python -m app.main analyze-month <YYYY-MM> --run
```

## Workflow

1. If the user gives a month and wants the full workflow, prefer `python -m app.main run-month <YYYY-MM>`.
2. Alias commands `submit-month` and `run-pipeline` are equivalent and may be easier for other agents to discover.
3. If the user wants staged execution, use `download-month` and `analyze-month --run`.
4. For a single task, use `python -m app.main download <task_id>` then `python -m app.main analyze <task_id> --run`.
5. Read task-level handoff data from `data/reports/<task_id>/summary.json`.
6. Read month-level handoff data from `data/reports/monthly/<YYYY-MM>/pipeline_manifest.json`.
7. Use `reaction_primers` and `ab1_mappings` as the source of truth for downstream EditR job construction.

## Important details

- Real task list endpoint: `GET /restapi/user-web/sequencing-orders`
- Real detail endpoint: `GET /restapi/user-web/sequencing-orders/{task_id}/reaction`
- Real download endpoint: `POST /restapi/user-web/sequencing-orders/sequencing-reaction-work-orders/docs-download`
- Download request body is a JSON array of reaction/work-order IDs
- Reaction detail contains primer metadata under `value.primer`
- `data/reports/<task_id>/summary.json` is the task-level handoff artifact
- `data/reports/monthly/<YYYY-MM>/month_summary.json` is the human-readable month summary
- `data/reports/monthly/<YYYY-MM>/pipeline_manifest.json` is the machine-oriented handoff artifact

## Mapping rules

- Prefer matching `ab1` files to reactions by `last_no` suffix
- Fallback to `sample_name + primer_name` when suffix matching fails
- If mappings are incomplete, inspect the extracted filenames and the reaction payload before guessing

## EditR handoff

When consuming EditR-ready outputs, build from:

- `ab1_mappings[].ab1_path`
- `ab1_mappings[].primer_name`
- `ab1_mappings[].primer_sequence` if present
- `ab1_mappings[].sample_name`

Do not infer primer sequence if the Tsingke payload leaves it blank; require an external reference or user-provided mapping.
