# AI judgment

**Where AI helped:** Claude profiled the data and wrote the Python, SQL, dashboard, tests, report and draft interpretations.

**How outputs were checked:** separate pandas recomputation of all 12 answers from the raw ZIP; asserted reconciliation; tests with small hand-worked inputs; a from-scratch rerun.

**A real mistake and its fix:** the first city mapping in the audit missed `BLR` and `Hyd`. That left 20,536 raw rows unmapped and reported 20,246 false order-versus-store city mismatches. The unmapped count exposed it. Both spellings were added, and `map_city()` now fails on unknown values (tested).

**Other bugs caught by running the code:** mixed timestamp formats crashed the first parser; a variable named `C` shadowed the formula category function; DuckDB decimal constants broke a dashboard sum (caught by the dashboard test).

**My own review (fill in before submitting):** which rows I hand-checked, which numbers I recomputed, what I changed.
