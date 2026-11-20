"""The merge: which extracted source entries (docs/standards/extracted/*.verified.json,
"<doc>:<index>") stand behind each checklist item. Existing items take every
entry the extraction mapped to them; the new items are defined here.
Edited by hand; `build.py` turns it into the checklist module and CHECKLIST.md."""

CLIN = ["ward", "icu", "operating_theatre", "emergency", "laboratory"]
BEDS = ["ward", "icu", "emergency"]
ALL = ["all"]

# topic of each existing item (for grouping in CHECKLIST.md)
EXISTING_TOPIC = {
    "IPC-01": "environmental_cleaning", "IPC-02": "environmental_cleaning", "IPC-03": "health_care_waste",
    "IPC-04": "health_care_waste", "IPC-05": "health_care_waste", "IPC-06": "health_care_waste",
    "IPC-07": "environmental_cleaning", "IPC-08": "hand_hygiene", "IPC-09": "hand_hygiene",
    "IPC-10": "environmental_cleaning", "IPC-11": "health_care_waste", "IPC-12": "health_care_waste",
    "IPC-13": "sanitation", "IPC-14": "environmental_cleaning", "IPC-15": "equipment",
    "IPC-16": "water", "IPC-17": "health_care_waste",
    "SAF-01": "exits_evacuation", "SAF-02": "exits_evacuation", "SAF-03": "fire_safety", "SAF-04": "fire_safety",
    "SAF-05": "fire_safety", "SAF-06": "electrical", "SAF-07": "electrical", "SAF-08": "electrical",
    "SAF-09": "medical_gases", "SAF-10": "building_fabric", "SAF-11": "building_fabric", "SAF-12": "building_fabric",
    "SAF-13": "building_fabric", "SAF-14": "building_fabric", "SAF-15": "exits_evacuation",
    "SAF-16": "building_fabric", "SAF-17": "fire_safety",
    "EQP-01": "equipment", "EQP-02": "equipment", "EQP-03": "equipment", "EQP-04": "equipment", "EQP-05": "equipment",
    "EQP-06": "exits_evacuation", "EQP-07": "equipment", "EQP-08": "medical_gases", "EQP-09": "fire_safety",
}
# extra entries for existing items beyond what the extraction mapped
EXISTING_EXTRA = {"EQP-09": ["07:200", "07:154", "07:60", "07:158"], "EQP-07": ["08:124"], "IPC-07": ["05:253"]}

# (code, domain, topic, title, what to look for, area types, severity, source entries)
NEW = [
 ("IPC-18", "ipc", "health_care_waste", "Waste bin set incomplete at a point of care",
  "Where care is given and a waste bin is in view: only one bin for everything, or the set of general-waste bin, infectious-waste bin and sharps container is plainly incomplete.",
  CLIN, "high", ["01:108", "01:34", "01:176", "03:44", "03:31", "06:0", "06:146", "09:217"]),
 ("IPC-19", "ipc", "health_care_waste", "Waste container not colour coded or not marked",
  "A waste bin or bag holding clinical waste that is not in the colour of its waste type, or an infectious-waste container with no biohazard symbol or label.",
  CLIN + ["waste_storage", "corridor"], "medium", ["06:8", "06:231", "06:14", "06:148", "06:31", "06:32", "09:154", "09:204", "03:24"]),
 ("IPC-20", "ipc", "health_care_waste", "Sharps container improvised, not puncture-proof or unmarked",
  "Used needles or blades kept in a bottle, carton, bag or other makeshift container, or a sharps box that is not rigid or carries no sharps or biohazard marking.",
  CLIN, "high", ["06:9", "06:232", "06:34", "09:86", "09:213", "05:223"]),
 ("IPC-21", "ipc", "health_care_waste", "Sharps container on the floor or out of reach",
  "A sharps box standing on the floor, perched above eye level, or far from where injections or procedures are plainly being done.",
  CLIN, "high", ["06:177", "06:35", "09:87", "09:122", "09:123", "09:77", "09:131"]),
 ("IPC-22", "ipc", "health_care_waste", "Waste bag open, untied or torn",
  "A filled waste bag left open, not tied shut, or torn with its contents showing or spilling.",
  CLIN + ["corridor", "waste_storage"], "medium", ["06:53", "06:83", "06:220", "02:90"]),
 ("IPC-23", "ipc", "health_care_waste", "Waste moved uncovered or carried by hand",
  "Waste bags being carried by hand or dragged, or a waste trolley with no lid, overloaded, or holding clinical and general waste together.",
  ["corridor", "waste_storage", "ward"], "medium", ["06:236", "06:80", "05:198", "06:49", "06:65", "06:167"]),
 ("IPC-24", "ipc", "health_care_waste", "Waste store open, unlocked or without a hazard sign",
  "The door or gate of a waste storage area standing open or with no lock, or no biohazard or warning sign on it.",
  ["waste_storage"], "high", ["06:91", "06:238", "06:149", "06:105", "06:110", "05:203", "05:229", "02:93"]),
 ("IPC-25", "ipc", "health_care_waste", "Hazardous and general waste stored together",
  "Clinical (yellow or biohazard-marked) waste bags or bins piled in the same heap, bay or container as general waste.",
  ["waste_storage", "corridor"], "high", ["06:88", "02:86", "06:3", "06:223"]),
 ("IPC-26", "ipc", "health_care_waste", "Stored waste exposed, or waste store floor broken or flooded",
  "Waste bags stored in the open under sun or rain or in an open skip, or a waste store with a bare-earth, broken or flooded floor.",
  ["waste_storage"], "medium", ["06:93", "06:87", "06:142", "02:92"]),
 ("IPC-27", "ipc", "health_care_waste", "Chemical or pharmaceutical waste open or unlabelled",
  "Bottles, drums or boxes of chemical or medicine waste with no label, standing open, leaking, or with loose medicines out of their packaging.",
  ["laboratory", "pharmacy", "waste_storage"], "high", ["06:18", "06:19", "06:130", "06:23", "09:207", "06:10"]),
 ("IPC-28", "ipc", "environmental_cleaning", "Animals, birds or pests present",
  "A cat, dog, bird, rodent or a swarm of insects in a care area, a kitchen or at stored waste; droppings or a torn insect screen.",
  ALL, "high", ["05:2", "06:94", "03:127", "01:73"]),
 ("IPC-29", "ipc", "hand_hygiene", "Shared cloth towel or wet bar soap at a handwash sink",
  "A reusable cloth towel hanging at a clinical handwash sink, or a bar of soap sitting in water with no draining rack.",
  CLIN + ["washroom"], "low", ["04:2", "04:29", "04:4", "04:93", "04:33"]),
 ("IPC-30", "ipc", "hand_hygiene", "Hand hygiene dispenser broken or obstructed",
  "A handrub or soap dispenser that is visibly broken or hanging off, or blocked by furniture or equipment so it cannot be reached.",
  CLIN + ["corridor", "washroom"], "medium", ["04:12", "04:59", "04:54", "04:65"]),
 ("IPC-31", "ipc", "environmental_cleaning", "Used gloves or protective equipment left lying about",
  "Used gloves, masks, aprons or gowns left on a bed, counter, trolley or the floor instead of in a waste bin.",
  CLIN + ["corridor", "washroom"], "medium", ["04:41", "05:30", "05:48", "05:112", "05:27", "08:75"]),
 ("IPC-32", "ipc", "ipc_general", "Beds crowded together or shared",
  "Patient beds, trolleys or mattresses touching or less than about a metre apart with no clear floor between them, or more than one patient on a bed.",
  BEDS, "high", ["03:11", "03:10", "03:20", "03:129", "03:131", "09:166", "09:60"]),
 ("IPC-33", "ipc", "sanitation", "Toilet out of order, blocked or damaged",
  "A toilet that is blocked, overflowing, broken, taped off or marked out of order, or with a cracked or leaking pan or cistern.",
  ["washroom"], "high", ["01:20", "02:82", "01:102"]),
 ("IPC-34", "ipc", "water", "Tap or pipe leaking",
  "Water dripping or running from a tap, pipe joint or hose; a corroded or disconnected pipe.",
  ["washroom", "kitchen", "laboratory", "ward", "icu", "emergency"], "medium", ["01:2", "09:197", "02:60"]),
 ("IPC-35", "ipc", "environmental_cleaning", "Chemical or cleaning solution in an unlabelled container",
  "A bottle, bucket or spray of cleaning solution, disinfectant or other chemical with no label, or in a reused drinks bottle.",
  ["store", "washroom", "ward", "laboratory", "pharmacy", "kitchen", "corridor", "waste_storage"], "high",
  ["05:120", "09:191", "09:184", "09:36", "09:258"]),
 ("IPC-36", "ipc", "environmental_cleaning", "Linen washed, dried or carried loose in a care area",
  "Laundry being washed or hung to dry in a ward or washroom, loose used linen carried or left in a corridor, or a linen bag leaking.",
  ["ward", "icu", "emergency", "corridor", "washroom"], "medium", ["05:257", "05:249", "05:253"]),
 ("IPC-37", "ipc", "environmental_cleaning", "Food uncovered or food-preparation surface dirty",
  "Food standing uncovered, or dirty worktops, boards or utensils where food is prepared.",
  ["kitchen"], "high", ["01:72", "01:73"]),
 ("IPC-38", "ipc", "environmental_cleaning", "Area too cluttered to clean",
  "Floors and surfaces so covered with boxes, equipment or belongings that they could not be cleaned.",
  CLIN + ["store", "washroom"], "low", ["05:68"]),
 ("IPC-39", "ipc", "ipc_general", "Food or drink where medicines or specimens are handled",
  "Food, cups or drink bottles on a medication trolley, drug preparation counter or nurses' clinical work surface, or in a medicine refrigerator.",
  ["ward", "icu", "emergency", "pharmacy"], "low", ["09:235", "09:257", "09:186"]),
 ("IPC-40", "ipc", "laboratory_biosafety", "Food, drink or personal belongings in the laboratory",
  "Food, drink, cups, bags, coats or phones on laboratory benches or among specimens, or food in a laboratory refrigerator.",
  ["laboratory"], "high", ["07:1", "07:2", "07:16"]),
 ("IPC-41", "ipc", "laboratory_biosafety", "Unlabelled specimens or reagent containers",
  "Tubes, bottles or containers of specimens, reagents or chemicals with no label, on a bench, in a rack or in a refrigerator.",
  ["laboratory"], "high", ["07:9", "07:76", "07:149"]),
 ("IPC-42", "ipc", "laboratory_biosafety", "Specimen containers open, leaking or soiled",
  "Specimen containers left uncapped, leaking, cracked or smeared on the outside; discarded cultures or specimens left open.",
  ["laboratory"], "high", ["07:73", "07:75", "07:69", "07:36", "07:82", "02:151"]),
 ("IPC-43", "ipc", "laboratory_biosafety", "Used pipettes, tips or slides loose on the bench",
  "Used pipette tips, pipettes, slides or swabs lying loose on a work bench instead of in a discard container.",
  ["laboratory"], "medium", ["07:142", "07:37"]),
 ("IPC-44", "ipc", "laboratory_biosafety", "Laboratory bench damaged, or paperwork among specimens",
  "Bench tops, floors or walls that are cracked, chipped or porous; request forms or paperwork lying in contact with specimens; the space under benches packed with stored items.",
  ["laboratory"], "medium", ["07:50", "07:49", "07:70", "07:10", "07:52"]),
 ("IPC-45", "ipc", "laboratory_biosafety", "Specimens carried open or loose",
  "Open specimen containers being carried, or specimens carried loose in the hand rather than in a tray, rack or closed box.",
  ["laboratory", "corridor"], "medium", ["07:229", "07:230", "07:231"]),

 ("SAF-18", "safety", "exits_evacuation", "Emergency exit locked or chained",
  "A door marked as an exit or fire exit with a chain, padlock or bar across it.",
  ALL, "critical", ["02:25"]),
 ("SAF-19", "safety", "building_fabric", "Railing or handrail missing or broken; damaged stairs",
  "A stair, ramp or landing with no handrail, a loose or broken railing, or broken or uneven steps.",
  ["corridor"], "high", ["02:8", "02:19", "09:13"]),
 ("SAF-20", "safety", "electrical", "Electrical fitting exposed to water",
  "A socket, switch, panel or electrical appliance that is wet, under a leak, or with a water pipe running or dripping over it.",
  ALL, "critical", ["02:32", "02:129"]),
 ("SAF-21", "safety", "energy_environment", "Light not working, broken or hanging loose",
  "A dark or unlit room, corridor, stair or toilet in use; a light fitting that is broken, has failed tubes or hangs from its wires.",
  ALL, "medium", ["02:37", "02:40", "01:114", "01:82", "03:27", "03:77", "09:7", "09:173"]),
 ("SAF-22", "safety", "building_fabric", "Fixture, duct or air-conditioning unit loose or hanging",
  "A wall sign, shelf, ceiling duct, fan or air-conditioning unit that is sagging, detached or poorly fixed, or a heavy item hung above a workstation or door.",
  ALL, "medium", ["02:10", "02:130", "02:127", "02:134", "02:131"]),
 ("SAF-23", "safety", "building_fabric", "Damaged door or cracked wall",
  "A door that is broken or coming off its frame, or a wall with a wide crack or broken plaster.",
  ALL, "low", ["02:2", "02:14"]),
 ("SAF-24", "safety", "medical_gases", "Gas cylinders in a corridor, or unmarked",
  "Medical gas cylinders stored in a corridor or walkway, cylinders with no identification marking, or other goods kept among the cylinders in a gas store.",
  ["corridor", "store", "ward", "icu", "emergency", "operating_theatre"], "high", ["02:111", "02:112", "02:107", "02:108", "02:109"]),
 ("SAF-25", "safety", "fire_safety", "Fire hose missing or not connected",
  "A fire hose cabinet or reel that is empty, with the hose missing, disconnected or tangled on the floor.",
  ["corridor"], "high", ["02:78"]),
 ("SAF-26", "safety", "worker_safety", "Medicines or hazardous chemicals left out or unlocked",
  "Medicines left out on a counter or an open, unattended medication trolley or cupboard; hazardous chemicals standing in the open rather than in a closed store.",
  ["ward", "icu", "emergency", "pharmacy", "laboratory", "store"], "high", ["09:176", "09:263", "09:188", "09:37", "09:251"]),
 ("SAF-27", "safety", "equipment", "Equipment above a patient or on an unstable surface",
  "A monitor, pump, cylinder or other heavy equipment placed on a shelf above a patient's bed, or balanced on a chair, box or other unstable surface.",
  ["ward", "icu", "emergency", "operating_theatre"], "high", ["02:146", "09:63"]),
 ("SAF-28", "safety", "fire_safety", "Handrub dispenser at a socket, switch or oxygen outlet",
  "An alcohol handrub dispenser mounted directly over or beside an electrical socket or switch, or next to an oxygen outlet.",
  ["ward", "icu", "emergency", "operating_theatre"], "medium", ["04:81", "04:82"]),
 ("SAF-29", "safety", "worker_safety", "Radiation area or radioactive waste without a warning sign",
  "The door of an X-ray, CT or other radiation room, or a container of radioactive waste, with no radiation warning sign.",
  ["ward", "emergency", "operating_theatre", "laboratory", "waste_storage"], "high", ["02:170", "09:23", "06:135", "06:11", "09:208"]),
 ("SAF-30", "safety", "worker_safety", "Area overcrowded",
  "A waiting area, corridor or work room so full of people, trolleys or beds that there is no room to move or work safely.",
  ["corridor", "emergency", "laboratory"], "medium", ["09:165", "09:54", "07:44"]),
 ("SAF-31", "safety", "laboratory_biosafety", "Laboratory door without a biohazard sign, or propped open",
  "A laboratory door with no biohazard symbol on it, or wedged open.",
  ["laboratory"], "medium", ["07:48", "07:47"]),

 ("EQP-10", "equipment", "equipment", "Equipment with no inspection sticker, or sticker overdue",
  "Medical equipment whose inspection or maintenance sticker shows a due date that has passed, is defaced, or is missing where other equipment plainly carries one.",
  CLIN, "low", ["08:26", "08:63", "08:168", "08:170", "08:25"]),
 ("EQP-11", "equipment", "equipment", "Equipment labelled defective still in use",
  "A device carrying a 'defective', 'do not use' or out-of-service label that is connected to a patient or plainly in use.",
  CLIN, "high", ["08:173"]),
 ("EQP-12", "equipment", "equipment", "Damaged tubing, hose or patient cable",
  "Cracked, kinked, taped or frayed tubing, hoses or patient leads on medical equipment.",
  ["ward", "icu", "emergency", "operating_theatre"], "medium", ["08:89", "08:124"]),
 ("EQP-13", "equipment", "equipment", "Medicine or laboratory refrigerator damaged or contents unsecured",
  "A medicine or specimen refrigerator with a broken or open door, or with contents stacked so that they can fall out.",
  ["pharmacy", "laboratory", "ward", "icu"], "medium", ["02:157", "02:152"]),
 ("EQP-14", "equipment", "equipment", "Stores disorganised, unlabelled or mixed",
  "Shelves of supplies with no labels or set places, cleaning products kept among medical supplies, or medical shelves with no lip or rail to stop items falling.",
  ["store", "pharmacy"], "low", ["09:244", "09:250", "09:254", "02:138"]),
]

# Why a photo-checkable source line was NOT made a checklist item (by entry prefix or id)
NOT_ADOPTED_REASONS = [
    ("people", "Concerns what a person is wearing or doing at that moment. Heads are blurred and the model is told not to judge people; not suited to an area photo."),
    ("absence", "Only the absence of something (a poster, sign, kit or record) - one photo cannot show that it is absent from the area; a strong source of false flags."),
    ("outdoor", "Outdoor water source, tank or plant - none of the area types staff photograph covers it."),
    ("covered", "Same visible problem as an adopted item; that item cites the principal sources."),
    ("niche", "Too specific or too rarely visible in an area photo to judge reliably."),
]


# ---- Pakistani law (binding; takes priority over WHO where more specific) ----------
# Hospital Waste Management Rules 2005: two colours only - YELLOW bags for risk
# waste (rule 16(3)), WHITE bags for non-risk waste (rule 16(8)); sharps in a
# yellow container marked "DANGER! CONTAMINATED SHARPS" (rule 16(4)).
# Wording of items rewritten to those specifics (code -> title or what to look for).
TITLES = {
    "IPC-18": "Risk and non-risk waste bins not both present at a point of care",
    "IPC-19": "Waste container in the wrong colour or not marked",
}
CUES = {
    "IPC-03": "A waste bin or bag filled past about three quarters or above its rim, with waste spilling out or piled on or beside it.",
    "IPC-04": "Waste in the wrong bin for its type: risk waste (used gloves, dressings, tubing, syringes, blood-stained items, discarded medicines) in a white-bagged general-waste bin, or food wrappers and paper in a yellow-bagged risk-waste bin. Only judge when the contents can be seen.",
    "IPC-12": "A waste bin in use with no lid (a risk-waste bin needs a pedal or swing lid), or with no bag lining it.",
    "IPC-18": "Where care is given and a waste bin is in view: only one bin for everything, or no separate yellow-bagged risk-waste bin, white-bagged general-waste bin and yellow sharps container.",
    "IPC-19": "A risk-waste bin not lined with a yellow bag, a general-waste bin not lined with a white bag, or a filled yellow bag with no label or no biohazard symbol on it.",
    "IPC-20": "Used needles or blades kept in a bottle, carton, bag or other makeshift container, or a sharps container that is not rigid, not yellow, or not marked 'DANGER! CONTAMINATED SHARPS'.",
    "IPC-22": "A filled waste bag left open, not sealed, stapled shut, filled past three quarters, or torn with its contents showing or spilling.",
    "IPC-23": "Waste bags being carried by hand or dragged; a waste trolley that is damaged, overloaded or without high sides; or yellow and white bags on the same trolley.",
    "IPC-24": "A waste storage area that is not fully enclosed, with its door or gate standing open or without a lock, or with no sign showing the biohazard symbol and saying that it stores risk waste.",
    "IPC-25": "Yellow-bagged risk waste piled in the same heap, bay or container as white-bagged general waste, or other materials kept in the risk-waste store.",
    "SAF-29": "The door of an X-ray, CT or other radiation room with no radiation warning sign, or radioactive waste that is not in a yellow drum marked 'RADIOACTIVE WASTE' with the radiation symbol.",
}

# IHRA Minimum Service Delivery Standards for Hospitals: extra backing for
# items (beyond what the extraction mapped), and the items it adds.
EXTRA = {
    "IPC-01": ["10:346"],
    "IPC-28": ["10:373"],
    "EQP-09": ["10:242", "10:342"],
    "EQP-13": ["10:310"],
}
TITLES["EQP-13"] = "Medicine or laboratory refrigerator damaged, unlocked or without a thermometer"
CUES["EQP-13"] = (
    "A medicine or specimen refrigerator with a broken or open door, contents stacked so that they can fall out, "
    "no lock, or no thermometer in or on it."
)
NEW += [
 ("IPC-46", "ipc", "ipc_general", "Sterile pack without indicator tape or label",
  "Wrapped sterile packs or instrument sets on a shelf or trolley with no indicator tape, or no label giving the contents and the sterilisation date.",
  ["operating_theatre", "store", "ward", "emergency", "icu"], "medium", ["10:337", "10:340"]),
 ("SAF-32", "safety", "exits_evacuation", "Ambulance bay or emergency entrance blocked",
  "Parked vehicles, trolleys, stalls or stored items blocking the ambulance bay or the emergency entrance; the entrance sign missing or unlit.",
  ["emergency"], "high", ["10:154", "10:153", "10:152"]),
 ("SAF-33", "safety", "worker_safety", "Patient records left out or unsecured",
  "Patient files or records lying open on counters, in corridors or in open, unattended shelves rather than in a closed cabinet or restricted room.",
  ["office", "ward", "store", "corridor", "emergency"], "medium", ["10:105"]),
]
