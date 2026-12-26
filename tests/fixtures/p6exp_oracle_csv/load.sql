COPY t1 FROM 'tests/fixtures/p6exp_oracle_csv/t_.csv' (FORMAT 'csv', allow_quoted_nulls false, quote '"', delimiter ',', header 1);
