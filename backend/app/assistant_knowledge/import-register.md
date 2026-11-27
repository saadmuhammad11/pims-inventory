# Import an existing register from Excel or CSV (Administrators)
> Step-by-step: bulk-loading items from a spreadsheet, with column matching and a check of every row.

## Steps
1. Open **Import**.
2. Choose the **Category** the file's items belong to, tap **Choose a file** (.xlsx or .csv), then **Upload and continue**.
3. **Match columns** - for each column in your file choose what it is (Item name, Serial number, Department...). The system suggests matches; set **The headings are in row** if it picked the wrong row. Columns you do not need can be ignored.
4. Tap **Check rows**. Every row is marked **Ready**, warning or error, with the reason. Nothing is saved yet.
5. Fix problems in your file and upload again, or tap **Download the error report**.
6. Tap **Import** to create the items.

## Good to know
- Tick **Save this matching for next time** to reuse it for files with the same headings.
- **Blank template** downloads an empty spreadsheet with the right headings.
- Rows matching an item already in the inventory are skipped, so uploading the same file twice does not double it.
- Dates like 03/04/2021 are read day-first (3 April) unless you choose otherwise.
- Find imported items in **Inventory** with the filter **How it was added** = Imported from a register.
- A large file is saved 100 rows at a time, so other people can keep registering items while it runs.
- If an import stops part way (for example the connection drops), the page says **Stopped part way**. The rows already saved stay in the inventory. Tap **Continue importing** to import the rest; nothing is imported twice.
- Every asset number is accounted for: if a number was ever issued without an item being saved, it is recorded as voided with the reason. The asset register PDF lists every number that is not in it and why.
