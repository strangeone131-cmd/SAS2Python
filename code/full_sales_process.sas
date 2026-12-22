/* SALES REPORT DEMO: a SAS job to be converted to Python

   WHAT THIS JOB DOES
     Reads a list of US states from one table, uses that list to pull one
     year of furniture sales from a second table, and produces a report of
     row counts and sales by product and month, with totals.

   PREMISE OF THE DEMO
     "Here is a SAS job and what it does." The same job is then converted
     to Python with the help of AI, and the two results are compared. The
     job deliberately uses SAS features that have no direct Python
     equivalent. Some steps could be written more simply. They are written
     this way on purpose, so the conversion has something real to prove.

   RULES FOR THE CONVERSION
     1. Convert what each step does, not only its final answer.
     2. Keep the two tables separate. Do not join or merge them (step 3).
     3. Convert RETAIN as a value carried from row to row. Do not replace
        it with a count function (step 6).
     4. Compare every result with the SAS output.

   Run the whole file in one go. */

/* ---- Settings ----
   WHY: everything that may change is kept here, so the job can be rerun
   for other states, another year or another batch size without editing
   the steps below. Use one year at a time: the report has one pair of
   columns per month name. */
%let source     = sashelp.us_data;             /* first table ("server A")   */
%let key        = statename;                   /* text column to collect     */
%let filter     = population_2010 > 4000000;   /* which rows to keep         */
%let target     = sashelp.prdsal2;             /* second table ("server B")  */
%let target_key = state;                       /* matching column there      */
%let sales_year = 1998;                        /* year of sales to pull      */
%let batch_size = 10;                          /* names sent per query       */

/* ---- Part 1: get the data ----
   PREMISE: the two tables are treated as if they were on two different
   database servers. A normal SQL join is not possible across the two, so
   the first table supplies a list of values, and that list is sent to
   the second table as a filter. */

/* 1. Collect the state names from the first table ("server A").
   WHAT: selects each state that passes the filter, once.
   WHY:  this is the list that will be sent to the other server. Its
         length is not known in advance, so nothing below assumes one. */
proc sql noprint;
   create table work.key_values as
   select distinct &key as key_value
   from &source
   where (&filter) and not missing(&key)
   order by key_value;
quit;

/* 2. Split the list into batches.
   WHAT: gives names 1-10 batch number 1, names 11-20 number 2, and so on.
   WHY:  databases limit how large a SQL statement can be, so a long list
         cannot always be sent in one query. The number of batches is
         worked out from the length of the list. */
data work.key_batches;
   set work.key_values;
   batch_no = ceil(_n_ / &batch_size);
run;

/* 3. Query the second table ("server B") once per batch.
   WHAT: for each batch, SELECT INTO puts the names into one macro
         variable (key_list1, key_list2, ...) as a quoted, comma-separated
         list. That list becomes the IN filter of a query on the second
         table, and PROC APPEND stacks the rows in work.matched.
   WHY:  this simulates two servers. Only the list of values passes from
         one to the other; the tables never meet in the same query.
   CONVERSION: keep the loop, with one filtered query per batch. A join,
         a merge or one single query would miss the point of this step. */
%macro query_in_batches;
   %local i key_count batch_count;

   proc sql noprint;
      select count(*), coalesce(max(batch_no), 0)
         into :key_count trimmed, :batch_count trimmed
      from work.key_batches;

      /* Start with an empty copy of the second table. */
      create table work.matched as
      select 0 as batch_no, *
      from &target
      where 0 = 1;
   quit;

   %put NOTE: &key_count names, &batch_count batches of up to &batch_size;

   %do i = 1 %to &batch_count;
      %global key_list&i;

      proc sql noprint;
         select quote(strip(key_value), "'")
            into :key_list&i separated by ','
         from work.key_batches
         where batch_no = &i;

         create table work.batch_pull as
         select &i as batch_no, *
         from &target
         where &target_key in (&&key_list&i)
           and year = &sales_year;
      quit;

      %put NOTE: key_list&i = &&key_list&i;

      proc append base=work.matched data=work.batch_pull;
      run;
   %end;

   %if &batch_count = 0 %then
      %put WARNING: No rows matched the filter, so no queries were sent.;
%mend query_in_batches;

%query_in_batches

/* 4. Show what each batch sent and what came back.
   WHAT: lists the names sent and rows returned for each batch.
   WHY:  proves that the batches ran and gives figures to check the Python
         version against. The join here only links two small summaries of
         this job's own work tables, not the two servers. */
proc sql;
   title "Queries sent to &target for &sales_year";
   select b.batch_no,
          b.names_sent,
          coalesce(m.rows_returned, 0) as rows_returned
   from (select batch_no, count(*) as names_sent
            from work.key_batches
            group by batch_no) as b
        left join
        (select batch_no, count(*) as rows_returned
            from work.matched
            group by batch_no) as m
        on b.batch_no = m.batch_no
   order by b.batch_no;

   title "All batches together";
   select count(*) as total_rows, count(distinct &target_key) as names_found
   from work.matched;
quit;
title;

/* ---- Part 2: the report ----
   PREMISE: overall sales by month for each product, across all the
   selected states. State is used to choose the data, not to report it. */

/* 5. Sort by month, then product.
   WHAT: puts all rows for the same month and product together. MONYR is
         the month and year.
   WHY:  step 6 works down the table one row at a time and depends on this
         order. FIRST.PRODUCT exists only because of the BY statement. */
proc sort data=work.matched out=work.sales_sorted;
   by monyr product;
run;

/* 6. Count the rows with RETAIN.
   WHAT: prod_count starts at 1, goes up by one on each row while the
         product stays the same, and restarts when the product or the
         month changes. Every row is kept, with its own count.
   WHY:  SQL COUNT would give the same total more simply. RETAIN is used
         on purpose. SAS normally clears a new variable at the start of
         each row; RETAIN keeps the last row's value. The demo tests
         whether the AI recognizes a RETAIN statement and converts it as
         one.
   CONVERSION: carry the previous row's value forward and test for a change
         of month or product. Do NOT use SQL COUNT, a group size, or a
         ready-made running count such as pandas cumcount.
   HOW TO CHECK: those shortcuts give the same numbers, so matching results
         do not prove this step was converted properly. Read the Python
         code for this step as well. */
data work.sales_counted;
   set work.sales_sorted;
   by monyr product;
   retain prod_count;
   if first.product then prod_count = 1;
   else prod_count = prod_count + 1;
run;

/* 7. Summarize to four columns: month, product, sales and count.
   WHAT: adds up ACTUAL and takes the highest prod_count in each group.
   WHY:  the highest count is the last value RETAIN reached, so the report
         depends on step 6. NWAY keeps only the month-and-product level.
   CONVERSION: take the maximum of prod_count. Do not count rows again.
   NOTE ON SALES AMOUNTS: ACTUAL in SASHELP.PRDSAL2 has more than two
         decimal places, even though real dollar amounts would not. This
         job adds up those original amounts. The CSV export rounded each
         one to two decimals, so totals made from the CSV (as in Python)
         can differ from SAS by a few cents. Counts are not affected. */
proc summary data=work.sales_counted nway;
   class monyr product;
   var actual prod_count;
   output out=work.monthly_summary(drop=_type_ _freq_)
          sum(actual)     = total_sales
          max(prod_count) = prod_count;
run;

title "Summary by month and product";
proc print data=work.monthly_summary noobs;
   format total_sales dollar16.2;
run;

/* 8. Add the totals.
   WHAT: without NWAY, one PROC SUMMARY returns every level at once:
         _TYPE_ 3 = product and month,  2 = product total (right side),
         _TYPE_ 1 = month total (bottom row),  0 = grand total.
   WHY:  shows a SAS feature that usually takes several separate
         groupings in Python. */
proc summary data=work.monthly_summary;
   class product monyr;
   var prod_count total_sales;
   output out=work.report_totals(drop=_freq_) sum=;
run;

/* 9. Make one row for each future column.
   WHAT: writes two rows for each month, count first and then sales, with
         a column name, a label and a sort position.
   WHY:  PROC TRANSPOSE turns rows into columns in the order it meets them.
         Setting the order here keeps the months in calendar order, each
         count beside its sales, and the totals last. */
data work.report_long;
   set work.report_totals;
   length month_name $ 9 col_name col_label $ 20;

   row_order = (_type_ in (0, 1));              /* totals row goes last */
   if row_order then product = 'TOTAL';

   if _type_ in (0, 2) then do;                 /* totals columns last  */
      month_name  = 'Total';
      month_order = 13;
   end;
   else do;
      month_name  = strip(put(monyr, monname9.));
      month_order = month(monyr);
   end;

   col_order = month_order * 2;
   col_name  = cats('Count_', month_name);
   col_label = catx(' ', month_name, 'count');
   value     = prod_count;
   output;

   col_order = month_order * 2 + 1;
   col_name  = cats('Sales_', month_name);
   col_label = catx(' ', month_name, 'sales');
   value     = total_sales;
   output;

   keep row_order product col_order col_name col_label value;
run;

proc sort data=work.report_long;
   by row_order product col_order;
run;

/* 10. Turn the rows into columns with PROC TRANSPOSE.
   WHAT: gives one row per product plus a TOTAL row, with a count and
         sales pair for each month and a pair of totals on the right.
   WHY:  PROC TRANSPOSE is widely used in SAS reports. Its BY, ID and
         IDLABEL statements together have no single Python equivalent. */
proc transpose data=work.report_long
               out=work.sales_report(drop=_name_ row_order);
   by row_order product;
   id col_name;
   idlabel col_label;
   var value;
run;

title "Count and sales by product and month";
proc print data=work.sales_report noobs label;
   format Count_: comma8. Sales_: dollar16.2;
   label product = 'Product';
run;
title;
