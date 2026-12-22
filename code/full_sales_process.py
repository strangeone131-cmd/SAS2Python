"""
SALES REPORT DEMO: Python version of full_sales_process.sas

The steps have the same numbers as the SAS file, so the two can be read
side by side. The two tables sit in two separate SQLite files that stand in
for two database servers. Each has its own connection, and only a list of
state names passes from one to the other.

NOTE ON SALES AMOUNTS: the sales in the SAS help table (SASHELP.PRDSAL2) have
more than two decimal places, which real dollar amounts would not have. The CSV
export rounded each one to two decimals, and Python reads that rounded data. SAS
adds up the unrounded amounts, so sales totals can differ by a few cents. The
counts are not affected.

Install once:   py -m pip install pandas
Run:            py code\\full_sales_process.py     (from the SAS2Python folder)
"""

import math
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

# ---- Settings (the %LET lines in SAS) ----
DATA = Path(__file__).resolve().parent.parent / "data"
OUTPUT = Path(__file__).resolve().parent.parent / "output"

SERVER_A = DATA / "server_a.db"            # first server
SERVER_B = DATA / "server_b.db"            # second server
SOURCE = "us_data"                         # table on server A
KEY = "statename"                          # text column to collect
FILTER = "population_2010 > 4000000"       # which rows to keep
TARGET = "prdsal2"                         # table on server B
TARGET_KEY = "state"                       # matching column there
SALES_YEAR = 1998                          # year of sales to pull
BATCH_SIZE = 10                            # names sent per query


def connect(path):
    """Open one server, read-only. Fails if the file is missing."""
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


# ---- Part 1: get the data ----

def collect_names():
    """Step 1. PROC SQL, SELECT DISTINCT: the names from server A."""
    sql = f"""
        SELECT DISTINCT {KEY}
        FROM {SOURCE}
        WHERE ({FILTER}) AND {KEY} IS NOT NULL
        ORDER BY {KEY}
    """
    with closing(connect(SERVER_A)) as server_a:
        return [row[0] for row in server_a.execute(sql)]


def split_into_batches(names):
    """Step 2. batch_no = ceil(_n_ / batch_size), for a list of any length."""
    batches = {}
    for n, name in enumerate(names, start=1):
        batches.setdefault(math.ceil(n / BATCH_SIZE), []).append(name)
    return batches


def query_in_batches(batches):
    """Step 3. SELECT INTO, the %DO loop and PROC APPEND.

    Each batch is one list of names, sent to server B in its own query.
    The ? marks are filled with the names, as &key_list1, &key_list2 were.
    """
    with closing(connect(SERVER_B)) as server_b:
        # An empty copy of the second table, as in SAS.
        matched = [pd.read_sql_query(
            f"SELECT 0 AS batch_no, * FROM {TARGET} WHERE 0 = 1", server_b)]

        for batch_no, key_list in batches.items():
            marks = ", ".join("?" for _ in key_list)
            sql = f"""
                SELECT {batch_no} AS batch_no, *
                FROM {TARGET}
                WHERE {TARGET_KEY} IN ({marks})
                  AND year = ?
                ORDER BY rowid
            """
            matched.append(pd.read_sql_query(
                sql, server_b, params=[*key_list, SALES_YEAR]))

    pulled = [table for table in matched if len(table)]
    return pd.concat(pulled, ignore_index=True) if pulled else matched[0]


def show_batches(batches, matched):
    """Step 4. What each batch sent and what came back."""
    print(f"Queries sent to {TARGET} for {SALES_YEAR}")
    print(f"{'batch':>7}{'names sent':>12}{'rows returned':>15}")
    for batch_no, key_list in batches.items():
        rows = int((matched["batch_no"] == batch_no).sum())
        print(f"{batch_no:>7}{len(key_list):>12}{rows:>15,}")
    print(f"Total rows: {len(matched):,}, "
          f"names found: {matched[TARGET_KEY].nunique()}\n")


# ---- Part 2: the report ----

def sort_sales(matched):
    """Step 5. PROC SORT; BY monyr product.

    A stable sort keeps tied rows in their original order, as SAS does.
    """
    return matched.sort_values(["monyr", "product"], kind="stable",
                               ignore_index=True)


def count_with_retain(sales):
    """Step 6. The DATA step with RETAIN prod_count.

    This is RETAIN, not a count function. The loop goes down the rows one
    at a time, as the DATA step does. prod_count is set outside the loop,
    so its value is still there when the next row is read.
    """
    prod_count = None                      # retain prod_count;
    last_month = last_product = None       # needed to work out first.product
    counts = []

    for month, product in zip(sales["monyr"], sales["product"]):
        first_product = month != last_month or product != last_product

        if first_product:                  # if first.product then
            prod_count = 1                 #    prod_count = 1;
        else:                              # else
            prod_count = prod_count + 1    #    prod_count = prod_count + 1;

        counts.append(prod_count)          # the row is written out
        last_month, last_product = month, product

    return sales.assign(prod_count=counts)


def summarize(sales):
    """Step 7. PROC SUMMARY NWAY: sum of ACTUAL, maximum of prod_count."""
    return sales.groupby(["monyr", "product"], as_index=False).agg(
        total_sales=("actual", "sum"),
        prod_count=("prod_count", "max"),
    )


def add_totals(summary):
    """Step 8. PROC SUMMARY without NWAY.

    SAS returns every level of total from one step. pandas needs one
    grouping for each level, so each _TYPE_ is built in turn.
    """
    levels = {0: [], 1: ["monyr"], 2: ["product"], 3: ["product", "monyr"]}
    values = ["prod_count", "total_sales"]
    parts = []
    for type_, by in levels.items():
        if by:
            part = summary.groupby(by, as_index=False)[values].sum()
        else:
            part = summary[values].sum().to_frame().T
        parts.append(part.assign(_type_=type_))
    return pd.concat(parts, ignore_index=True)


def make_long(totals):
    """Step 9. One row for each future column, count first and then sales."""
    rows = []
    for row in totals.to_dict("records"):
        is_total_row = row["_type_"] in (0, 1)       # goes last
        is_total_column = row["_type_"] in (0, 2)    # goes last
        if is_total_column:
            month_name, month_order = "Total", 13
        else:
            month = pd.Timestamp(row["monyr"])
            month_name, month_order = month.month_name(), month.month

        for offset, (prefix, value) in enumerate(
                [("Count", row["prod_count"]), ("Sales", row["total_sales"])]):
            rows.append({
                "row_order": int(is_total_row),
                "product": "TOTAL" if is_total_row else row["product"],
                "col_order": month_order * 2 + offset,
                "col_name": f"{prefix}_{month_name}",
                "value": value,
            })
    return pd.DataFrame(rows).sort_values(
        ["row_order", "product", "col_order"], ignore_index=True)


def transpose(long):
    """Step 10. PROC TRANSPOSE; BY row_order product; ID col_name.

    pivot puts the new columns in alphabetical order, so the order from
    step 9 is applied again. SAS keeps the order in which it meets them.
    """
    column_order = (long.sort_values("col_order")["col_name"]
                    .drop_duplicates().tolist())
    report = (long.pivot(index=["row_order", "product"],
                         columns="col_name", values="value")
              .sort_index()[column_order]
              .reset_index()
              .drop(columns="row_order"))
    report.columns.name = None
    for column in column_order:
        if column.startswith("Count_") and report[column].notna().all():
            report[column] = report[column].astype(int)
    return report


def print_report(report, months_per_block=3):
    """Print the report as SAS lays it out: a row for each product and a
    count and sales pair of columns for each month, totals last.

    All 27 columns are too wide for a command window, so the columns are
    printed in blocks. The saved CSV file has them all in one table.
    """
    shown = pd.DataFrame({"Product": report["product"]})
    for column in report.columns[1:]:
        prefix, month_name = column.split("_")
        style = "{:,.0f}" if prefix == "Count" else "${:,.2f}"
        shown[f"{month_name} {prefix.lower()}"] = report[column].map(style.format)

    columns = list(shown.columns[1:])
    size = months_per_block * 2
    for start in range(0, len(columns), size):
        block = shown[["Product", *columns[start:start + size]]]
        print(block.to_string(index=False), "\n")


# ---- Check against SAS ----

ROUNDING_NOTE = """\
Note on sales amounts:
  The sales in the SAS help table (SASHELP.PRDSAL2) have more than two
  decimal places, even though real dollar amounts would not. The CSV
  export rounded each one to two decimals. SAS adds up the original
  amounts and Python adds up the rounded ones, so any small difference
  in sales above comes from that rounding. Counts are not affected."""


def to_number(series):
    """Turn SAS text such as $55,745.01 into a number."""
    return (series.astype(str).str.replace(r"[$,]", "", regex=True)
            .astype(float))


def compare(title, python, sas, count_columns, sales_columns, counts):
    """Compare every count and sales figure with the SAS export.

    PRDSAL2.csv holds sales rounded to the cent, so each row can be up to
    half a cent away from SAS. That sets the largest difference rounding
    can explain: half a cent for each row behind the figure.
    """
    wrong_counts = sum(int((python[c] != sas[c]).sum()) for c in count_columns)
    figures, exact, largest, unexplained = 0, 0, 0.0, 0
    for sales, count in zip(sales_columns, counts):
        difference = (python[sales] - sas[sales]).abs()
        figures += len(difference)
        exact += int((difference < 0.005).sum())
        largest = max(largest, difference.max())
        unexplained += int((difference > 0.005 * python[count] + 0.005).sum())

    print(title)
    print(f"  Counts that differ from SAS:       {wrong_counts}")
    print(f"  Sales figures the same to the cent: {exact} of {figures}")
    print(f"  Largest sales difference:          ${largest:.2f}")
    print(f"  Differences rounding can't explain: {unexplained}\n")


def compare_with_sas(summary, report):
    files = [DATA / "MONTHLY_SUMMARY.csv", DATA / "SALES_REPORT.csv"]
    if not all(file.exists() for file in files):
        print("SAS results not found in the data folder, so nothing was "
              "compared.")
        return
    sas_summary, sas_report = (pd.read_csv(f, encoding="utf-8-sig")
                               for f in files)

    sas_summary["total_sales"] = to_number(sas_summary["total_sales"])
    ours = summary.assign(monyr=pd.to_datetime(summary["monyr"])
                          .dt.strftime("%b%y").str.upper())
    keys = ["MONYR", "PRODUCT"]
    if (ours[["monyr", "product"]].values.tolist()
            != sas_summary[keys].values.tolist()):
        print("The monthly summary has different rows from SAS.")
        return
    compare("Monthly summary compared with SAS", ours, sas_summary,
            ["prod_count"], ["total_sales"], ["prod_count"])

    ours = report.rename(columns={"product": "PRODUCT"})
    if (list(ours.columns) != list(sas_report.columns)
            or list(ours["PRODUCT"]) != list(sas_report["PRODUCT"])):
        print("The report has different rows or columns from SAS.")
        return
    count_columns = [c for c in ours.columns if c.startswith("Count_")]
    sales_columns = [c for c in ours.columns if c.startswith("Sales_")]
    compare("Final report compared with SAS", ours, sas_report,
            count_columns, sales_columns, count_columns)
    print(ROUNDING_NOTE)


def main():
    batches = split_into_batches(collect_names())      # steps 1 and 2
    matched = query_in_batches(batches)                # step 3
    show_batches(batches, matched)                     # step 4
    if matched.empty:
        print("No sales matched, so there is no report.")
        return

    sales = count_with_retain(sort_sales(matched))     # steps 5 and 6
    summary = summarize(sales)                         # step 7
    report = transpose(make_long(add_totals(summary))) # steps 8, 9 and 10

    print(f"Count and sales by product and month, {SALES_YEAR}")
    print_report(report)

    OUTPUT.mkdir(exist_ok=True)
    summary.round(2).to_csv(OUTPUT / "python_monthly_summary.csv", index=False)
    report.round(2).to_csv(OUTPUT / "python_sales_report.csv", index=False)
    print(f"Saved both results in {OUTPUT}\n")

    compare_with_sas(summary, report)


if __name__ == "__main__":
    main()
