# Equipment downtime report (Administrators)
> How many days each critical machine (MRI, CT, ventilators, dialysis...) was out of service, and how quickly vendors came and fixed it. How to open it, filter it, download it, and how the days are counted.

Who: Administrators.

## Steps
1. Open **Equipment downtime** in the menu, under **Administration**.
2. Choose the period with **From** and **To** (empty: from 1 January this year to today), and if needed a **Department** or **Category**.
3. **Critical equipment only** is ticked: untick it to see every item.
4. Read the tiles: **Machines tracked**, **Days out of service**, **Out of service now**, **Average availability**.
5. **Machines, worst first** lists each machine with its **Days down**, **Availability**, **Repairs**, **Repair cost** and whether it is down now.
6. **Vendor turnaround** shows, for each vendor company, the **Days to come** and **Days to fix** (average / longest) and how many calls are **Waiting for a visit**.
7. Tap **Download PDF** or **Download Excel** for a copy to send or print.

## How the days are counted
- From the repair records: a repair counts from the day it was logged to the day it was fixed. An open repair counts up to today.
- Two repairs of the same machine at the same time are counted once.
- Only days inside the chosen period count.
- Days to come = from **Called on** to **Came on** on the repair. Days to fix = from **Called on** to the day the repair was closed.

## Good to know
- Only categories marked **Critical equipment** (in **Categories & fields**) are tracked by default. If the report is empty, mark those categories first.
- The figures are only as good as the repair records: log a repair the day a machine breaks, fill in the vendor and **Called on**, record **Came on** with **Vendor details**, and close it the day it is fixed.
