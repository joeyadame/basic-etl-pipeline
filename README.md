# EIA Electricity ETL Pipeline

## Purpose

This project extracts daily electricity generation by fuel type for the ERCOT
region from the U.S. Energy Information Administration (EIA) API, transforms the
records with Python, validates data quality, and loads the result into
PostgreSQL for SQL analysis.

The current milestone intentionally supports one dataset only. Multi-dataset
support is a future goal after the baseline pipeline is stable.

## Current Architecture

- `src/main.py` orchestrates the pipeline.
- `src/config.py` loads required environment configuration.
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

## Setup

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Create a local environment file:

```bash
cp .env.example .env
```

Then fill in the values in `.env`.

## Environment Variables

- `EIA_API_KEY`: required EIA API key.
- `DATABASE_URL`: required SQLAlchemy PostgreSQL connection URL. The pipeline
  does not default to a database target.
- `DAILY_GENERATION_TABLE`: optional final table name. Defaults to
  `daily_generation`.
- `REQUEST_TIMEOUT_SECONDS`: optional API request timeout. Defaults to `30`.
- `EIA_PAGE_SIZE`: optional API pagination size. Defaults to `5000`.
- `TEST_DATABASE_URL`: optional PostgreSQL URL used by integration tests. If it
  is unset, tests use `DATABASE_URL`; if neither is configured, integration
  tests skip.

Example:

```env
EIA_API_KEY=your_eia_api_key_here
DATABASE_URL=postgresql+psycopg2://postgres@localhost:5432/eia_energy
DAILY_GENERATION_TABLE=daily_generation
REQUEST_TIMEOUT_SECONDS=30
EIA_PAGE_SIZE=5000
```

## Run The Pipeline

```bash
python src/main.py
```

The pipeline fails fast if required configuration is missing, the EIA API
returns malformed data, validation fails, or PostgreSQL loading fails.

## Run Tests

Run unit tests only:

```bash
python -m pytest -m "not integration"
```

Run PostgreSQL integration tests:

```bash
python -m pytest -m integration
```

Run the full test suite:

```bash
python -m pytest
```

Unit tests do not call the live EIA API or a live PostgreSQL database. API
behavior is mocked so unit tests remain deterministic.

Integration tests use a temporary PostgreSQL schema and exercise actual table
creation, constraints, inserts, validation failure, and transaction rollback.
Set `TEST_DATABASE_URL` if the tests should use a database different from the
pipeline database.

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
