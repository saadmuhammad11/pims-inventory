# Area checks for administrators: review queue, issues, compliance and settings
> For administrators: how to review what the model flagged, raise and manage issues, read the compliance report, and change the checklist, shift times and other settings.

Administrators review area checks; they are not asked to send them. Everything is under **Area Checks** in the menu: **Review queue**, **Issues**, **Compliance** and **Checklist settings**.

## Review what the model flagged
1. Open **Review queue**. The number beside it in the menu is how many flags are waiting.
2. Flags are grouped by location and shift. Each photo shows a box where the model saw the problem.
3. Read the description and the confidence. A flag marked **Low confidence** has a dashed box: the model was not sure.
4. If it is a real problem, tap **Confirm**, set the **Severity** and **Assign to** if you wish, and tap **Raise issue**.
5. If the same problem is already an open issue at that location, the button says **Add to issue**: the photo is added to that issue instead of opening a second one.
6. If the model was wrong, tap **False positive**, say what it got wrong if you can, and tap **Reject**.

## Correct where a check was taken
A check is recorded for the person's usual location. If they were somewhere else:
1. Open **Review queue** and find the photo.
2. Tap **Wrong place? Change location** beside it.
3. Under **Taken at**, choose the right location and tap **Change location**.
4. Its flags move to the new location and are kept. If that is a different kind of area, the photo is also checked against that area's checklist and anything new is added. This cannot be done once one of its flags has been confirmed or rejected.

## Manage an issue
1. Open **Issues** and tap an issue.
2. Tap **Assign / edit** to choose who deals with it, change the **Severity** or the **Due date**, or link an **Inventory item** by its asset id (for equipment; you can also log a repair for it).
3. The person it is assigned to is notified, and sends an **“after” photo** when it is dealt with. The issue then shows **Resolved - to check**.
4. Read the panel that says what the model made of the “after” photo, and look at the photo yourself.
5. Tap **Close issue**, or **Not fixed** and say what still needs doing.

## See who is sending their checks
1. Open **Compliance**.
2. Choose **From**, **To** and a **Department**.
3. The page shows the submission rate by shift, department, person and day, and the list of missed checks.
4. Tap **Excel** or **PDF** to download the report.
5. The **Area health** tab shows each location: open issues, problems that keep coming back, and when it was last checked.
6. The **AI accuracy** tab shows, for each checklist item, how many of the model's flags were real.

## Change the checklist
1. Open **Checklist settings**, tab **Checklist**.
2. Tap **Add checklist item**, or **Edit** on an item.
3. Fill in **What is wrong**, **What the model should look for**, the **Severity** and the areas it is checked in. Only add things that can be seen in a photo.
4. Tap **Stop checking** to switch an item off. Nothing already flagged is lost.

## Set the kind of each area
1. Open **Checklist settings**, tab **Area types**.
2. For each location choose what kind of place it is (ward, ICU, corridor and so on).
3. A photo taken in a location with no area type cannot be checked. Once you choose one, checks already sent from that location are analysed automatically.

## Try the whole flow with a test check
1. Open **Checklist settings**, tab **Test a check**.
2. Under **Who to ask**, tick the people to test with. Someone excused or deactivated is not asked.
3. Set **Open for (minutes)** and **Remind after (minutes)**.
4. Tap **Send test check now**. They are notified at once.
5. Watch **Recent tests**: it shows when each person was told and reminded, and whether their check was sent or missed.
6. A test is not counted in the compliance report. A photo sent in answer to it is analysed like any other.

## Change shift times, the window and other settings
1. Open **Checklist settings**, tab **Shifts & timing**.
2. Under **Shift times**, tap **Edit** to change a time, **Switch off** to stop a shift, or **Add shift**.
3. Below, set the time allowed to submit, when the reminder is sent, the low-confidence threshold, the days allowed to resolve an issue for each severity, and how long photos are kept.
4. Tap **Save settings**. Changes apply from the next round.

## Excuse someone, or set their shifts
1. Open **Checklist settings**, tab **People**.
2. Tap **Edit** beside the person.
3. Set their **Usual location**, the **Shifts they work**, **On leave until**, or tick **Excused from area checks**.
4. Tap **Save**.

## Good to know
- Critical flags (a blood spill, a blocked exit, exposed wiring, sharps left out) are notified to every administrator the moment they are flagged.
- The **Analysis queue** panel on the Review queue page shows how many checks are waiting. If some could not be analysed, tap **Show** and **Run again**.
- Opening someone's photo at full size is recorded in the **Activity log**.
- Photos with no issues are deleted after the number of days set; photos of an issue are kept until it is closed, plus the number of days set. The record of the check, the flags and your decisions are kept.
- An issue that passes its due date is notified to the person it is assigned to and to administrators.
