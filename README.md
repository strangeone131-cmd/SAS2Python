# SAS to Python demo

A SAS reporting job, converted to Python with the help of AI, step by step.

**Start with the demo page: [https://strangeone131-cmd.github.io/SAS2Python/](https://strangeone131-cmd.github.io/SAS2Python/)**

It covers where the data comes from, what the job does, the problems that came up and how they were solved, and the finished report. Open "For technical reviewers" at the bottom to see all 10 steps with the SAS and Python code side by side.

## What the job does
It picks US states from one table, uses that list to pull one year of furniture sales from a second table, and reports counts and sales by product and month. The two tables are treated as if they were on two different database servers, so they are never joined.

## SAS features it covers
- `SELECT INTO` macro variable lists, sent to the second table in batches of 10
- `RETAIN` with `FIRST.` processing, converted as a value carried from row to row and not replaced with a count
- `PROC SUMMARY`, including every level of total from one step
- `PROC TRANSPOSE`, with month columns kept in calendar order

## Result
Compared with the output exported from SAS, every count in the report is identical. Sales agree to within 3 cents for each product and month, and 10 cents on a grand total of $2,747,689.72. The SAS table holds sales with more than two decimal places, and the CSV export used for Python rounded them.

## Files
| File | What it is |
|---|---|
| [`docs/index.html`](docs/index.html) | The source file of the demo page (use the link at the top to view it) |
| [`code/full_sales_process.sas`](code/full_sales_process.sas) | The SAS job, with notes on each step |
| [`code/full_sales_process.py`](code/full_sales_process.py) | The Python version, with the same step numbers |

## Data
The data is not included. Both tables, `SASHELP.US_DATA` and `SASHELP.PRDSAL2`, come with SAS, so the SAS program runs as it is. The Python version reads the same two tables from SQLite files named `data/server_a.db` and `data/server_b.db`.
