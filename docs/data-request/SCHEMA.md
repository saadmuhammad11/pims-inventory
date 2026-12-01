# PIMS item schema and field review

What a user sees and fills in when registering an item, as the system stands on 23 November 2026. Read from the live database (read-only), the seed scripts and the Add Item form (`frontend/src/pages/items/AddItemPage.tsx`). The companion workbook `PIMS_Data_Request.xlsx` asks the PIMS administration for the real values.

## Summary

- Categories: 6 active (plus 1 inactive test category, left out).
- Fields a user fills in: 49 (21 common to every item, 28 category-specific), plus 8 system-generated.
- Classification: 11 dropdown, 14 dropdown + "Other", 24 free entry.
- Required today: Category, Item name, Make, Model, Date of manufacture, Department, Purchase date, Purchase price (`ITEM_REQUIRED_FIELDS`, plus name, category and department, which the system always needs). No custom field is required.
- Labels: the form's own labels are in English and Urdu. Category names, custom-field labels and their dropdown options are shown exactly as an administrator typed them (English only today).

**Where values come from.** *Hardcoded*: built into the system (statuses, condition scale, area types). *Seeded*: starter data the setup script creates and an administrator can change in Administration > Categories & fields / Departments & locations (categories, custom fields, departments, locations). *Demo*: sample items made by the demo script (every manufacturer, supplier and custom value in the database today) - none of it is PIMS's real data. *Typed*: free text per item.

**Classes.** Dropdown = a fixed list. Dropdown + Other = mostly fixed, new values appear. Free entry = unique per item. System-generated = the user never fills it.

## Categories

| Name | Code | Description | Active | Items now |
|---|---|---|---|---|
| IT & Electronics | ITE | Computers, printers, displays, network and other electronic equipment | yes | 31 |
| Medical Equipment | MED | Diagnostic, therapeutic and life-support equipment | yes | 54 |
| Furniture | FUR | Beds, chairs, desks, cabinets and other furniture | yes | 21 |
| Electrical | ELE | Generators, UPS units, stabilisers and other electrical equipment | yes | 13 |
| HVAC | HVC | Air conditioners, chillers and ventilation equipment | yes | 9 |
| Vehicles | VEH | Ambulances and other hospital vehicles | yes | 2 |
| Zz UI check | ZZUI | Created by an automated UI check | **no** (test) | 1 |

## Common fields (every category)

In the order of the Add Item form (steps: Category, Photos, Details, Condition, Review).

| Label (English) | Label (Urdu) | Key | Section | Type | Required | AI fills | Current options | Values come from | Class | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| Category | قسم | `category_id` | Step 1 - Category | dropdown | Required | AI suggests one from the photos | the 6 categories | seeded starter data (seed.py; admin can edit) | **Dropdown** | A fixed, short list run by the administration. |
| Full item photo | پورے سامان کی تصویر | `photos (product)` | Step 2 - Photos | photo | Optional | - | - | taken per item | **Free entry** | A photo of this particular item. |
| Label / serial plate photo | لیبل / سیریل پلیٹ کی تصویر | `photos (label)` | Step 2 - Photos | photo | Optional | AI reads it | - | taken per item | **Free entry** | A photo of this item's own plate. |
| Item name | سامان کا نام | `name` | Identification | text | Required | Yes | - | typed per item (free text) | **Dropdown + Other** | The same kinds of item recur ("Patient monitor", "Office chair"); a list per category keeps names consistent so reports can count them. "Other" for the rare new kind. |
| Make (manufacturer) | کمپنی (بنانے والی) | `manufacturer` | Identification | text | Required | Yes | - | typed per item (free text); current values are demo data (seed_demo.py) | **Dropdown + Other** | A known set of makes, but new ones arrive with new purchases. Today it is free text, and the data already has "HP" and "Hp" as two makes. |
| Model | ماڈل | `model` | Identification | text | Required | Yes | - | typed per item (free text) | **Free entry** | Hundreds of models across makes; a list could never be complete. (Suggestions from earlier entries would still help.) |
| Date of manufacture | بننے کی تاریخ | `manufacture_date` | Identification | date | Required | No | - | typed per item (free text) | **Free entry** | A date particular to this unit. |
| Serial number | سیریل نمبر | `serial_number` | Identification | text | Optional | Yes | - | typed per item (free text) | **Free entry** | Unique to each item. |
| Description | تفصیل | `description` | Identification | long text | Optional | No | - | typed per item (free text) | **Free entry** | Free description of this item. |
| Department | شعبہ | `department_id` | Where it is | dropdown | Required | No | the 7 departments | seeded starter data (seed.py; admin can edit) | **Dropdown** | The owning department: a fixed list. |
| Location | جگہ | `location_id` | Where it is | dropdown (rooms of the chosen department) | Optional | No | the 14 locations | seeded starter data (seed.py; admin can edit) | **Dropdown** | Rooms and wards are a fixed list per department. |
| Custodian | ذمہ دار | `custodian_name` | Where it is | text | Optional | No | - | typed per item (free text) | **Dropdown + Other** | The person responsible is usually someone on the staff list or a post (e.g. ward in-charge); free text spells the same person many ways. |
| Status | حالت | `status` | Where it is | dropdown | Optional (default In use) | No | In use / In store / Under repair (Condemned and Disposed only through approval) | hardcoded in the system | **Dropdown** | Fixed by the system: each status has rules (approval, read-only after disposal). |
| Purchase date | خریداری کی تاریخ | `purchase_date` | Purchase and warranty | date | Required | No | - | typed per item (free text) | **Free entry** | A date particular to this purchase. |
| Purchase price (PKR) | خریداری کی قیمت (PKR) | `purchase_cost` | Purchase and warranty | money | Required | No | - | typed per item (free text) | **Free entry** | An amount particular to this purchase. |
| Supplier / vendor | بیچنے والا | `supplier` | Purchase and warranty | text | Optional | No | - | typed per item (free text); current values are demo data (seed_demo.py) | **Dropdown + Other** | The hospital buys from a known set of suppliers; new ones are added from time to time. |
| PO or invoice number | PO یا بل نمبر | `po_invoice_number` | Purchase and warranty | text | Optional | No | - | typed per item (free text) | **Free entry** | Unique to each purchase. |
| Funding source / budget head | پیسے کہاں سے آئے / بجٹ ہیڈ | `funding_source` | Purchase and warranty | text | Optional | No | - | typed per item (free text); no values recorded yet | **Dropdown + Other** | Budget heads and funding sources are a set list in government accounts; donations may need "Other". |
| Warranty expiry | وارنٹی ختم ہونے کی تاریخ | `warranty_expiry` | Purchase and warranty | date | Optional | No | - | typed per item (free text) | **Free entry** | A date particular to this purchase. |
| Notes | نوٹ | `notes` | Notes | long text | Optional | No | - | typed per item (free text) | **Free entry** | Anything else about this item. |
| Condition rating | کنڈیشن کا نمبر | `condition_rating` | Step 4 - Condition | scale 1-10 | Optional | No | 1-10: 10 New / perfect; 7-9 Good, minor wear; 4-6 Working, with issues; 1-3 Barely working / needs replacement | hardcoded in the system | **Dropdown** | Already a fixed scale with a written meaning for each band. |

## Custom fields per category

Labels and options exactly as stored; no Urdu (shown as typed). All optional; none required today.

### IT & Electronics (ITE)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Processor | `processor` | text | Optional | Yes | - | - | **Dropdown + Other** | Computers are bought in batches with a handful of processor models. |
| RAM (GB) | `ram` | number | Optional | Yes | - | 8, 16, 32 (demo) | **Dropdown** | Memory comes in standard sizes. |
| Storage | `storage` | text | Optional | Yes | - | - | **Dropdown + Other** | Standard sizes and types (e.g. SSD/HDD); free text writes them many ways. |
| Operating system | `os` | text | Optional | No | - | Ubuntu 24.04, Windows 11 Pro (demo) | **Dropdown** | A short, known list of operating systems in use. |
| MAC address | `mac_address` | text | Optional | Yes | - | - | **Free entry** | Unique to each device. |
| IP address | `ip_address` | text | Optional | No | - | - | **Free entry** | Unique per device (and may change if assigned automatically). |
| Screen size (inches) | `screen_size` | number | Optional | Yes | - | - | **Dropdown + Other** | Screens come in standard sizes; new sizes appear. |

### Medical Equipment (MED)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Criticality | `criticality` | dropdown | Optional | No | life-support, high, medium, low | - | **Dropdown** | Already a dropdown: a fixed risk scale the hospital should confirm. |
| Last calibration date | `last_calibration_date` | date | Optional | Yes | - | - | **Free entry** | A date particular to this unit. |
| Next calibration due | `next_calibration_due` | date | Optional | Yes | - | - | **Free entry** | A date particular to this unit (drives the calibration alerts). |
| Calibration agency | `calibration_agency` | text | Optional | No | - | PSQCA accredited lab (demo) | **Dropdown + Other** | A small set of accredited labs; occasionally a new one. |
| AMC/CMC vendor | `amc_vendor` | text | Optional | No | - | Biomed Services Islamabad, Medequips Pvt Ltd, TechCare Engineers (demo) | **Dropdown + Other** | A known set of service contractors; new contracts bring new ones. |
| AMC expiry | `amc_expiry` | date | Optional | No | - | - | **Free entry** | A date particular to this contract (drives the AMC alerts). |

### Furniture (FUR)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Material | `material` | text | Optional | Yes | - | Steel, Steel and fabric, Wood (demo) | **Dropdown + Other** | A few materials cover nearly all furniture. |
| Dimensions | `dimensions` | text | Optional | No | - | - | **Free entry** | Measurements of this item. |
| Colour | `colour` | text | Optional | Yes | - | Beige, Black, Grey (demo) | **Dropdown + Other** | A few standard colours; free text spells them many ways (Grey/Gray). |

### Electrical (ELE)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Power rating | `power_rating` | text | Optional | Yes | - | - | **Free entry** | A rating of this unit (better as a number + unit than free text). |
| Voltage | `voltage` | text | Optional | Yes | - | 220 V (demo) | **Dropdown + Other** | Mains and equipment voltages are a few standard values. |
| Phase | `phase` | dropdown | Optional | Yes | single, three | - | **Dropdown** | Already a dropdown: single or three phase. |

### HVAC (HVC)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Capacity (tons) | `capacity_tons` | number | Optional | Yes | - | 1.5, 2, 4 (demo) | **Dropdown + Other** | Air conditioners come in standard tonnages. |
| Refrigerant type | `refrigerant_type` | text | Optional | Yes | - | - | **Dropdown** | A short list of refrigerant gases. |
| Last service date | `last_service_date` | date | Optional | No | - | - | **Free entry** | A date particular to this unit. |
| Next service due | `next_service_due` | date | Optional | No | - | - | **Free entry** | A date particular to this unit (drives the service alerts). |

### Vehicles (VEH)

| Label | Key | Type | Required | AI fills | Current options | Values in the data now | Class | Why |
|---|---|---|---|---|---|---|---|---|
| Registration number | `registration_number` | text | Optional | Yes | - | - | **Free entry** | Unique to each vehicle. |
| Chassis number | `chassis_number` | text | Optional | No | - | - | **Free entry** | Unique to each vehicle. |
| Engine number | `engine_number` | text | Optional | No | - | - | **Free entry** | Unique to each vehicle. |
| Fuel type | `fuel_type` | dropdown | Optional | No | petrol, diesel, cng, hybrid, electric | - | **Dropdown** | Already a dropdown: a fixed list. |
| Odometer (km) | `odometer` | number | Optional | No | - | - | **Free entry** | A reading of this vehicle at one moment. |

## System-generated fields

| Field | Key | How it is set |
|---|---|---|
| Asset ID | `asset_id` | PIMS-{CODE}-{YEAR}-{000001}, numbered per category and year; never changes |
| Registered by / on | `created_by / created_at` | the signed-in user and the time |
| Last changed | `updated_at` | set on every change |
| Imported | `is_imported / import_batch_id` | set when the item came from a spreadsheet import |
| AI accuracy record | `ai_filled_fields` | what AI suggested and whether the person changed it |
| Locked | `locked_at / locked_by` | set when an administrator locks the record |
| Deleted | `deleted_at` | set when an administrator deletes (records are kept) |
| Repair figures | `repair count, total repair cost, replacement candidate` | always calculated from the repair log |

## Reference lists the form depends on

| List | Where it is used | Values now | Source |
|---|---|---|---|
| Departments | Department | Radiology (RAD), ICU (ICU), Emergency (ER), IT (IT), Administration (ADM), Cardiology (CAR), Pathology (PATH) | seeded starter data (seed.py; admin can edit) |
| Locations | Location (filtered by department) | 14 rooms in 6 blocks: Radiology: Block A, Floor Ground, X-Ray Room 1; Radiology: Block A, Floor Ground, CT Suite; ICU: Block B, Floor 1, Medical ICU; ICU: Block B, Floor 1, Surgical ICU; Emergency: Block C, Floor Ground, Triage; Emergency: Block C, Floor Ground, Resus Bay; IT: Admin Block, Floor 1, Server Room; IT: Admin Block, Floor 1, IT Office; Administration: Admin Block, Floor Ground, Reception; Administration: Admin Block, Floor 2, Accounts Office; Cardiology: Block D, Floor 2, Cath Lab; Cardiology: Block D, Floor 2, CCU; Pathology: Block E, Floor Ground, Main Lab; Pathology: Block E, Floor Ground, Blood Bank | seeded starter data (seed.py; admin can edit) |
| Area types | Each location's kind (decides the area-check checklist) | Ward, ICU, Operating theatre, Emergency, Laboratory, Pharmacy, Store, Corridor / waiting area, Washroom, Office, Kitchen, Waste storage area | hardcoded in the system |
| Statuses | Status | In use, In store, Under repair, Condemned, Disposed | hardcoded in the system |
| Condition scale | Condition rating | 1-10 in four described bands | hardcoded in the system |
| Manufacturers | Make | 43 names, e.g. APC, B. Braun, Barco, Canon, Carrier, Cisco, Cummins, Dell... | demo data (seed_demo.py) (free text) |
| Suppliers | Supplier / vendor | Al-Hamd Enterprises, Hospital Supply Corporation, IT Vision, Medisys Pakistan | demo data (seed_demo.py) (free text) |
| Funding sources / budget heads | Funding source | none recorded | free text |
| Service vendors | AMC/CMC vendor | Biomed Services Islamabad, Medequips Pvt Ltd, TechCare Engineers, In-house workshop (repairs) | demo data (seed_demo.py) (free text) |
| Custodians | Custodian | 125 items carry a typed name; none is linked to a user account | free text |

## Fields that look unnecessary, duplicated or awkward

| Field | Observation |
|---|---|
| Description and Notes | Two long free-text boxes; people will not know which to use. Consider keeping one. |
| Custodian | Free text on the form, although the system can link an item to a user account (API only). Names will be spelt differently; a list of staff or posts would fix it. |
| Make (manufacturer) | Free text today: the data already holds "HP" and "Hp" as two makes. |
| AMC/CMC vendor, Calibration agency, Supplier | Three separate free-text lists of companies that may overlap; one shared list of companies could serve all three. |
| IP address | Changes when assigned automatically; may belong in the IT team's records rather than the asset register. |
| Odometer (km) | A reading taken once at registration goes stale at once; it belongs in a log, not on the record. |
| Next calibration / service due, AMC expiry | Typed by hand; if an interval were recorded the next date could be worked out. |
| Power rating, Voltage (Electrical) | Free text: the data holds entries such as "No idea" and part numbers. A number with a unit, or a list, would be cleaner. |
| Screen size (inches) in IT & Electronics | Only meaningful for displays and laptops, but shown for every IT item. |
| "Zz UI check" category and "Zz UI dept" department | Inactive test entries left by automated checks; not shown on the form and left out of the workbook. |

## Fields that look missing for a hospital asset register

Suggestions for PIMS to accept or reject (the workbook lists them on "Fields per Category").

| Category | Field | Why |
|---|---|---|
| common | Old register / tag number | The number in the existing paper or Excel register, so imported items can be matched to it. |
| common | Installation / commissioning date | When the item went into service, which can differ from the purchase date. |
| common | Expected useful life (years) | Needed to plan replacement and depreciation. |
| common | Donated (yes/no) and donor | Donated equipment is common in public hospitals; "funding source" may cover it. |
| Medical Equipment | Calibration interval (months) | Would let "next calibration due" be worked out from the last calibration. |
| Medical Equipment | Electrical safety test date | A routine check for patient-connected equipment. |
| IT & Electronics | Computer / host name | How IT staff find the device on the network. |
| HVAC | Type (split / window / cassette / central) | Basic to planning HVAC maintenance. |
| Vehicles | Insurance expiry; token tax / fitness expiry | Dated documents every vehicle must keep current. |
| Electrical | Battery replacement date (UPS) | UPS batteries wear out on a schedule. |

## What PIMS is asked to fill in

See the workbook's Instructions sheet. In short: confirm the categories and the fields of each, and give the real values for every dropdown list. Every value pre-filled in the workbook comes from this system's starter or demo data and is marked **Example – please replace**.
