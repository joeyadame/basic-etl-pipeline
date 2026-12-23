# EIA Electricity ETL Pipeline

## Purpose

This project extracts daily electricity generation by fuel type for the ERCOT
region from the U.S. Energy Information Administration (EIA) API, transforms the
records with Python, validates data quality, and loads the result into
Lakebase Postgres for SQL analysis.

The current milestone intentionally supports one dataset only. Multi-dataset
support is a future goal after the baseline pipeline is stable.

## Current Architecture

- `src/main.py` orchestrates the pipeline.
- `src/config.py` reads the two credentials from a Databricks workspace secret scope.
- `src/extract.py` calls the EIA API and paginates results.
- `src/transform.py` normalizes API records into a pandas DataFrame.
- `src/validate.py` contains row-count, schema, null, domain, and duplicate-key
  validation.
- `src/load.py` loads validated data into PostgreSQL.
- `SQL/data_check.sql` contains manual SQL checks and exploratory analysis.
- `tests/` contains deterministic pytest unit tests and PostgreSQL integration
  tests for the loader.

## Data Flow

EIA API
-> extraction
-> extraction row-count validation
-> transformation
-> transformation validation
-> PostgreSQL staging table
-> loaded row-count validation
-> final `daily_generation` table

## Run in a Databricks Git folder

1. Switch the Git folder to the `databricks` branch and pull the latest commit.
2. Select Python compute with access to the EIA API and the Lakebase endpoint.
   Install the packages in [requirements.txt](requirements.txt) in the environment
   that runs the file. On standard serverless job compute you can add
   `-r /Workspace/<path-to-git-folder>/requirements.txt` under **Environment and
   Libraries**. Replace the example path with the full workspace path.
3. Confirm that your user (or a job's **Run as** identity) has `READ` access to
   the workspace secret scope `eia-energy-pipeline`.
4. Open [src/main.py](src/main.py) and run the entire file with **Shift+Enter**.
   For a job, choose **Python script**, select **Workspace** as the source, and
   browse to the same file. No script parameters are required.

A successful run prints `[LOAD] Loaded <count> rows into daily_generation.`
The count is reported after the transaction commits. Each run replaces the
previous snapshot. The database role needs permission to create tables in the
target schema and drop and rename the pipeline's tables.

### Credentials and defaults

The pipeline uses the Databricks SDK to read these two workspace secrets on
each run. It does not load a local file or read pipeline settings from
environment variables.

| Key in `eia-energy-pipeline` | Value |
| --- | --- |
| `EIA_API_KEY` | EIA API key |
| `DATABASE_URL` | Full SQLAlchemy PostgreSQL URL for the Lakebase native password role, including the database name and TLS setting (`sslmode=require` or stronger) |

Use the URL alone, without a `psql` command or surrounding quotes. Percent-encode
special characters in the username and password. Keep credential values out of
Git and notebook output. This branch does not generate Lakebase OAuth tokens.

[PipelineConfig](src/config.py) sets the table to `daily_generation`, the EIA
request timeout to 30 seconds and the page size to 5,000 rows. For the local
Postgres.app setup, use the [main branch](https://github.com/joeyadame/basic-etl-pipeline/tree/main).

See [workspace secret scopes](https://docs.databricks.com/aws/en/security/secrets/workspace-secret-scopes)
and [Python script tasks](https://docs.databricks.com/aws/en/jobs/tasks/python-script).

## Run tests

Install the development dependencies and run the unit tests without workspace
or database access.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -m "not integration"
```

The optional PostgreSQL integration tests use a separate `TEST_DATABASE_URL`
secret in the same scope. This key is only for tests. They skip if it is
unavailable and never fall back to the pipeline's `DATABASE_URL`. Use a test
database where the role can create and drop temporary schemas.

```bash
python -m pytest -m integration
```

## Validation Strategy

Current validation checks:

- API metadata total matches extracted record count.
- Transformed row count matches extracted row count.
- Loaded PostgreSQL row count matches transformed row count.
- Required columns exist: `period`, `respondent`, `fueltype`, `value`.
- Required fields are not null.
- `period` parses as an EIA daily `YYYY-MM-DD` date.
- `value` converts to an integer.
- The pipeline does not reject negative `value` records
  because live EIA records for this endpoint can contain them.
- `period + respondent + fueltype` is unique for the current dataset.

The business key is justified for this endpoint because the request is faceted
to one respondent/timezone and returns one daily value per fuel type. If the API
query changes, this key should be re-evaluated.

## Database Loading

This is a full-snapshot pipeline for the current EIA query. Each successful run
loads the complete current result set for ERCOT daily fuel-type data and swaps
that complete snapshot into the final table.

The loader does not write directly with `if_exists='replace'`. Instead, it:

1. Creates a constrained staging table.
2. Appends the transformed DataFrame into staging.
3. Validates the staging row count.
4. Swaps staging into the final table inside a PostgreSQL transaction.
5. Validates the final loaded row count.

The final table has:

- `period TIMESTAMP NOT NULL`
- `respondent VARCHAR(4) NOT NULL`
- `fueltype VARCHAR(3) NOT NULL`
- `value BIGINT NOT NULL`
- Primary key: `period`, `respondent`, `fueltype`

### Load Semantics And Idempotency

Idempotency means that rerunning the pipeline with the same extracted records
should leave the final table in the same logical state. The current
staging-and-swap model is idempotent for full snapshots: loading the same 20,521
records twice produces the same final table.

This model fits the current dataset because the EIA API response represents the
current authoritative result set for the selected query. A future extraction may
include one additional day, corrected historical values, fewer records, or
changed values. Full-snapshot replacement handles those cases by making the
database match the latest validated API snapshot.

The realistic loading alternatives are:

- Full snapshot with staging/swap: simple, correction-friendly, and easy to
  reason about. It can remove rows if the source snapshot shrinks, so row-count
  and business validation matter.
- `INSERT ... ON CONFLICT DO UPDATE`: useful for incremental feeds, but it does
  not naturally remove records that disappeared from the source snapshot without
  additional delete/reconciliation logic.
- Append-only ingestion: preserves history of every observed API response, but
  requires an additional "current view" or deduplication layer before analysis.

For now, full snapshot with staging/swap is the chosen model. Upserts are not
implemented yet because they add complexity without solving a demonstrated
problem for this single authoritative snapshot.

## Current Limitations

- The pipeline supports only the current ERCOT daily fuel-type dataset.
- There are no API retries yet.
- The final table is still replaced after staging validation; dependent views or
  permissions would need extra care in a production database.
- The pipeline is idempotent for full snapshots, but it is not an incremental
  upsert pipeline.
- Analytical SQL is still early and should be expanded around clear business
  questions after ingestion is stable.
