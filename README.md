# ERCOT daily electricity generation

A Python batch pipeline that collects daily electricity generation by fuel type
from the [U.S. Energy Information Administration](https://www.eia.gov/electricity/930-content/about.html)
and publishes a validated snapshot to Lakebase Postgres. The resulting table
supports questions such as which fuels drove a month’s generation and when
the largest day-to-day changes happened.

This branch targets Databricks. Use [main](https://github.com/joeyadame/basic-etl-pipeline/tree/main)
for local PostgreSQL and Postgres.app instructions.

```mermaid
flowchart LR
    A[EIA API] --> B[Paginated requests]
    B --> C[pandas validation]
    C --> D[(Staging table)]
    D --> E{Row count matches?}
    E -->|Yes| F[(daily_generation)]
    E -->|No| G[Roll back]
```

## How a run works

[The Python entry point](src/main.py) runs on a single driver. Each row in
`daily_generation` represents one Central calendar day, balancing authority
(`ERCO` for ERCOT) and fuel type. The primary key is
`(period, respondent, fueltype)`. The `value` column stores signed integers.
Negative net generation is valid.

1. [Extract](src/extract.py) reads up to 5,000 rows per request. The first
   response supplies both records and the total. Sorting by date and fuel type
   breaks ties when a day spans two pages. A changing total or unexpected page
   length stops the run.
2. [Transform](src/transform.py) normalizes the response and parses dates and
   integer values. [Validation](src/validate.py) checks required fields,
   duplicate keys, coverage and row counts before any database writes.
3. [Load](src/load.py) inserts into `daily_generation_staging` with a primary
   key and non-null constraints. It checks the staging count, replaces the
   target and checks the final count within one PostgreSQL transaction. A failed
   check rolls the transaction back.

A full refresh captures historical corrections. Replaying the same input
produces the same rows. Each run holds the full dataset in driver memory and
replaces the table object. Dependent views can prevent a swap and table-specific
grants do not carry over. Revisit this approach before introducing downstream
views or a larger hourly feed.

## Run on Databricks

### 1. Configure workspace access

The running identity needs `READ` access to the
[workspace secret scope](https://docs.databricks.com/aws/en/security/secrets/workspace-secret-scopes)
`eia-energy-pipeline`. [Configuration](src/config.py) reads two keys at runtime.

| Key | Value |
| --- | --- |
| `EIA_API_KEY` | EIA API key |
| `DATABASE_URL` | PostgreSQL connection URL for a Lakebase native password role, including the database and `sslmode=require` or stronger |

Store the URL alone without quotes or a `psql` command. Percent-encode special
characters in the username and password. The database role must be able to
create tables in the target schema and own or have permission to replace the
pipeline tables. The compute must be able to reach EIA and Lakebase.

### 2. Run the Python script

Pull the `databricks` branch in a workspace Git folder. Use the packages in
[requirements.txt](requirements.txt) in the environment that runs the script.
Open [src/main.py](src/main.py) and run the full file, or create a
[Python script task](https://docs.databricks.com/aws/en/jobs/tasks/python-script)
with **Workspace** as the source and select that file. No arguments are needed.

For a standard serverless Python task, open **Environment and Libraries** and
add `-r /Workspace/<path-to-git-folder>/requirements.txt` using the file’s
actual absolute workspace path. Leave the schedule off for the first run.

### 3. Check the result

The run log reports rows extracted, date range, distinct days, fuel series and
elapsed time. A `Committed` message appears only after the database transaction
succeeds. In the Lakebase SQL editor, compare the row count and dates with
the log.

```sql
SELECT COUNT(*) AS rows_loaded,
       MIN(period)::date AS first_day,
       MAX(period)::date AS latest_day,
       COUNT(DISTINCT period) AS days_loaded,
       COUNT(DISTINCT fueltype) AS fuel_types
FROM daily_generation;
```

| Signal | Behavior |
| --- | --- |
| Missing credential, failed request, invalid or empty data, future date, duplicate key, count mismatch or database error | Fail the run. The previous committed snapshot stays in place. |
| Latest date behind EIA’s usual publication window | Log a warning. At 10 a.m. Central the freshness cutoff advances from two days ago to yesterday. |
| Missing days between a fuel’s first and last observations | Log the count per affected series. Fuel categories can start and end on different dates. Missing observations are never filled with zeroes. |

The warnings describe the incoming data. They do not block a refresh or
guarantee that a snapshot includes every previously reported row.

## Scheduling guidance

After a successful manual run and rerun, configure a Lakeflow Job using
[Git provider](https://docs.databricks.com/aws/en/jobs/git), the `databricks`
branch and `src/main.py`. Keep job dependencies in sync with the deployed
revision. A path to a workspace Git folder still requires manual syncing.
Set maximum concurrent runs to one because the loader uses a shared staging
table. Configure failure notifications and check the run identity’s scope access.

A suggested schedule is 11 a.m. in `America/Chicago`, an hour after
[EIA’s typical release](https://www.eia.gov/electricity/930-content/about.html).
The schedule is configured in the workspace and is not created by this script.

## Explore the data

[Lakebase SQL examples](analytics/generation.sql) calculate monthly fuel shares
and rankings, year-to-date generation and the 20 largest daily changes.
The daily comparison excludes gaps so a missing date cannot make a multiday
change appear to be a one-day move.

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
