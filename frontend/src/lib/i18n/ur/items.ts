// Urdu for the 'items' screens (inventory list, add item, one item, QR
// stickers). English text -> everyday Urdu. See lib/i18n/tr.ts.
export const items: Record<string, string> = {
  // --- statuses and condition (features/items/format.ts) ---
  'In use': 'استعمال میں',
  'In store': 'اسٹور میں',
  'Under repair': 'مرمت میں',
  Condemned: 'ناکارہ',
  Disposed: 'نکال دیا گیا',
  'New / perfect': 'نیا / بالکل ٹھیک',
  'Good, minor wear': 'اچھا، تھوڑا سا پرانا',
  'Working, with issues': 'چل رہا ہے، مگر خرابی ہے',
  'Barely working / needs replacement': 'مشکل سے چلتا ہے / بدلنا پڑے گا',

  // --- inventory list ---
  Inventory: 'سامان کی فہرست',
  'All recorded hospital assets.': 'ہسپتال کا سارا لکھا ہوا سامان۔',
  'Add item': 'نیا سامان لکھیں',
  'Search asset ID, serial, manufacturer, model or name':
    'سامان کا نمبر، سیریل، کمپنی، ماڈل یا نام سے ڈھونڈیں',
  'Search inventory': 'سامان ڈھونڈیں',
  Filters: 'چھانٹیں',
  View: 'دکھانے کا طریقہ',
  Table: 'جدول',
  Cards: 'کارڈ',
  'All categories': 'سب قسمیں',
  'All departments': 'سب شعبے',
  'Ward / unit': 'وارڈ / یونٹ',
  'All wards and units': 'سب وارڈ اور یونٹ',
  'With a location': 'جگہ طے ہے',
  'Any status': 'کوئی بھی حالت',
  'Condition from': 'کنڈیشن کم سے کم',
  Any: 'کوئی بھی',
  to: 'زیادہ سے زیادہ',
  'Warranty expiring': 'وارنٹی ختم ہونے والی ہے',
  'Any time': 'کبھی بھی',
  'Within 30 days': '30 دن کے اندر',
  'Within 60 days': '60 دن کے اندر',
  'Within 90 days': '90 دن کے اندر',
  'Within 6 months': '6 مہینے کے اندر',
  'Repairs': 'مرمت',
  'All items': 'سارا سامان',
  'Replacement candidates (frequent repairs)': 'بدلنے والا سامان (بار بار مرمت)',
  Photos: 'تصویریں',
  'No photo': 'تصویر نہیں',
  'No photo yet': 'ابھی تصویر نہیں',
  'Has a photo': 'تصویر موجود ہے',
  'How it was added': 'کیسے لکھا گیا',
  'Imported from a register': 'رجسٹر سے لایا گیا',
  'Registered by hand': 'ہاتھ سے لکھا گیا',
  'Import #{id} only': 'صرف فائل نمبر {id} والا',
  'Clear filters': 'چھانٹ ہٹائیں',
  '1 item': '1 سامان',
  '{count} items': '{count} سامان',
  'Every item in this list, with all details and category fields as columns':
    'اس فہرست کا سارا سامان، پوری تفصیل کے ساتھ',
  'Preparing…': 'تیار ہو رہا ہے…',
  'Export to Excel': 'Excel فائل بنائیں',
  'Clear': 'صاف کریں',
  'Print 1 QR sticker': '1 QR اسٹیکر پرنٹ کریں',
  'Print {count} QR stickers': '{count} QR اسٹیکر پرنٹ کریں',
  'No items match your search and filters.': 'اس تلاش میں کوئی سامان نہیں ملا۔',
  'No items have been registered yet.': 'ابھی تک کوئی سامان نہیں لکھا گیا۔',
  'Select {id}': '{id} چنیں',
  'Select all on this page': 'اس صفحے کا سب چنیں',
  Item: 'سامان',
  'Make / model': 'کمپنی / ماڈل',
  Serial: 'سیریل',
  Condition: 'کنڈیشن',
  Warranty: 'وارنٹی',
  Pagination: 'صفحے',
  'Page {page} of {pages}': 'صفحہ {page} / {pages}',
  'Repaired frequently - consider replacing': 'بار بار مرمت ہوئی ہے - بدلنے کا سوچیں',
  'Replace?': 'بدلیں؟',
  'Imported from a register - open it to add a photo':
    'رجسٹر سے لایا گیا - تصویر لگانے کے لیے کھولیں',

  // --- add item: steps and buttons ---
  Details: 'تفصیل',
  Review: 'ایک نظر دیکھ لیں',
  'Step {step} of {steps}': 'قدم {step}، کل {steps}',
  'Save item': 'سامان محفوظ کریں',
  'Suggest category': 'قسم بتائیں',
  'Skip photos': 'تصویر کے بغیر آگے',
  'Choose a category to continue.': 'آگے جانے کے لیے قسم چنیں۔',
  'Choose a condition rating to continue.': 'آگے جانے کے لیے کنڈیشن کا نمبر چنیں۔',
  'Add a photo so AI can suggest a category, or go back and choose one.':
    'تصویر لگائیں تاکہ AI قسم بتا سکے، یا واپس جا کر خود چنیں۔',

  // --- add item: AI ---
  'Filled in by AI, but it is not sure ({percent}%). Check this against the item.':
    'یہ AI نے لکھا ہے مگر اسے پکا یقین نہیں ({percent}%)۔ سامان سے ملا کر دیکھ لیں۔',
  'Filled in by AI ({percent}% confident). You can change it.':
    'یہ AI نے لکھا ہے ({percent}% یقین)۔ آپ بدل سکتے ہیں۔',
  'AI · check': 'AI · دیکھ لیں',
  'Reading the label…': 'لیبل پڑھا جا رہا ہے…',
  'Looking at the photos…': 'تصویریں دیکھی جا رہی ہیں…',
  'AI can fill in details from your photos.': 'AI آپ کی تصویروں سے تفصیل لکھ سکتا ہے۔',
  'Read details from photos': 'تصویروں سے تفصیل پڑھیں',
  'AI is reading the photos…': 'AI تصویریں پڑھ رہا ہے…',
  'You can start typing — AI only fills fields you have left empty.':
    'آپ لکھنا شروع کر سکتے ہیں — AI صرف خالی خانے بھرتا ہے۔',
  'AI has looked at the photos.': 'AI نے تصویریں دیکھ لی ہیں۔',
  'AI could not read any details from these photos. Please fill them in.':
    'AI ان تصویروں سے کچھ نہیں پڑھ سکا۔ تفصیل خود لکھ دیں۔',
  'AI filled in 1 field.': 'AI نے 1 خانہ بھر دیا۔',
  'AI filled in {count} fields.': 'AI نے {count} خانے بھر دیے۔',
  '1 highlighted in amber needs a careful check.': 'پیلے رنگ والا 1 خانہ دھیان سے دیکھیں۔',
  '{count} highlighted in amber need a careful check.':
    'پیلے رنگ والے {count} خانے دھیان سے دیکھیں۔',
  'Check them against the item — you can change any of them.':
    'سامان سے ملا کر دیکھ لیں — آپ کچھ بھی بدل سکتے ہیں۔',
  'Re-run': 'دوبارہ پڑھیں',
  'AI suggestion': 'AI کا مشورہ',
  'AI took too long to read the photos. Please fill in the details.':
    'AI کو تصویریں پڑھنے میں بہت دیر لگی۔ تفصیل خود لکھ دیں۔',
  'AI could not read the photos.': 'AI تصویریں نہیں پڑھ سکا۔',
  'AI auto-fill could not be reached. Please fill in the details.':
    'AI سے رابطہ نہیں ہو سکا۔ تفصیل خود لکھ دیں۔',

  // --- add item: duplicates ---
  'This manufacturer and serial number is already registered':
    'اس کمپنی اور سیریل نمبر کا سامان پہلے سے لکھا ہوا ہے',
  'Check you are not registering the same item twice. You can still save.':
    'دیکھ لیں کہ ایک ہی سامان دو بار تو نہیں لکھ رہے۔ پھر بھی محفوظ کر سکتے ہیں۔',

  // --- add item: category and photos ---
  'Not sure? Take photos first': 'پکا نہیں پتا؟ پہلے تصویر لیں',
  'AI will suggest a category from them.': 'AI ان سے قسم بتا دے گا۔',
  'Full item photo': 'پورے سامان کی تصویر',
  'The whole item, clearly visible. Add more angles if useful.':
    'پورا سامان صاف نظر آئے۔ ضرورت ہو تو دوسری طرف سے بھی تصویر لیں۔',
  'Label / serial plate photo': 'لیبل / سیریل پلیٹ کی تصویر',
  'A close-up of the sticker or plate showing the make, model and serial number.':
    'اسٹیکر یا پلیٹ کی قریب سے تصویر جس پر کمپنی، ماڈل اور سیریل نمبر لکھا ہو۔',
  'Remove photo': 'تصویر ہٹائیں',
  'Uploading…': 'بھیجی جا رہی ہے…',
  'Take another photo': 'ایک اور تصویر لیں',
  'Take photo': 'تصویر لیں',
  'Choose from files': 'فون کی تصویروں سے چنیں',
  'Add a photo': 'تصویر لگائیں',
  'Add photos': 'تصویریں لگائیں',
  'Label photo': 'لیبل کی تصویر',
  'Item photo': 'سامان کی تصویر',
  'No photos': 'کوئی تصویر نہیں',
  'No photos added. You can save without them, but photos make audits much easier.':
    'کوئی تصویر نہیں لگائی۔ اس کے بغیر بھی محفوظ ہو جائے گا، مگر تصویر سے جانچ آسان ہوتی ہے۔',

  // --- add item: details ---
  Identification: 'پہچان',
  'Item name': 'سامان کا نام',
  'e.g. Patient monitor, Office chair': 'جیسے مریض کا مانیٹر، دفتر کی کرسی',
  'Make (manufacturer)': 'کمپنی (بنانے والی)',
  Model: 'ماڈل',
  'Date of manufacture': 'بننے کی تاریخ',
  'From the label or serial plate. If it shows only a month, choose the 1st.':
    'لیبل یا سیریل پلیٹ سے دیکھیں۔ صرف مہینہ لکھا ہو تو پہلی تاریخ چنیں۔',
  'Serial number': 'سیریل نمبر',
  'Leave empty if the item has none (e.g. furniture).':
    'اگر سامان پر نہیں ہے (جیسے فرنیچر) تو خالی چھوڑ دیں۔',
  Description: 'تفصیل',
  '{category} details': '{category} کی تفصیل',
  'Where it is': 'کہاں رکھا ہے',
  'Select…': 'چنیں…',
  'Not specified': 'نہیں بتایا',
  Custodian: 'ذمہ دار',
  'The person responsible for this item.': 'وہ شخص جس کے ذمے یہ سامان ہے۔',
  'Purchase and warranty': 'خریداری اور وارنٹی',
  '(date and price are required)': '(تاریخ اور قیمت ضروری ہیں)',
  'Purchase date': 'خریداری کی تاریخ',
  'Purchase price (PKR)': 'خریداری کی قیمت (PKR)',
  'Purchase price': 'خریداری کی قیمت',
  'Purchase cost': 'خریداری کی قیمت',
  'Supplier / vendor': 'بیچنے والا',
  Supplier: 'بیچنے والا',
  'PO or invoice number': 'PO یا بل نمبر',
  'PO / invoice number': 'PO / بل نمبر',
  'PO / invoice': 'PO / بل',
  'Funding source / budget head': 'پیسے کہاں سے آئے / بجٹ ہیڈ',
  'Funding source': 'پیسے کہاں سے آئے',
  'Warranty expiry': 'وارنٹی ختم ہونے کی تاریخ',
  Manufacturer: 'کمپنی',
  'Location and purchase': 'جگہ اور خریداری',
  'Item name is required.': 'سامان کا نام ضروری ہے۔',
  'Department is required.': 'شعبہ ضروری ہے۔',
  'Location is required.': 'جگہ ضروری ہے۔',
  'Choose from the list, or type another name.': 'فہرست میں سے چنیں، یا کوئی اور نام لکھیں۔',
  '{label} is required.': '{label} ضروری ہے۔',
  'Purchase price must be a number.': 'خریداری کی قیمت ہندسوں میں لکھیں۔',

  // --- add item: condition ---
  'Condition rating': 'کنڈیشن کا نمبر',
  'Choose a rating from 1 to 10.': '1 سے 10 تک نمبر چنیں۔',
  'How to rate': 'نمبر کیسے دیں',

  // --- add item: saved ---
  'Item saved': 'سامان محفوظ ہو گیا',
  'QR code for {id}': '{id} کا QR کوڈ',
  'Print the sticker and fix it to the item where it can be scanned.':
    'اسٹیکر پرنٹ کر کے سامان پر ایسی جگہ لگائیں جہاں سے اسکین ہو سکے۔',
  'Add another item': 'ایک اور سامان لکھیں',
  'View item': 'سامان دیکھیں',

  // --- one item ---
  'Imported from a register - no photo yet.': 'رجسٹر سے لایا گیا - ابھی تصویر نہیں۔',
  'Label of {name}': '{name} کا لیبل',
  'Show label photo': 'لیبل کی تصویر دکھائیں',
  'Show item photo': 'سامان کی تصویر دکھائیں',
  'Transfers': 'منتقلی',
  'Status history': 'حالت کا ریکارڈ',
  'Audit history': 'تبدیلیوں کا ریکارڈ',
  'This record has been deleted. It is kept for reference and cannot be changed.':
    'یہ ریکارڈ ہٹا دیا گیا ہے۔ صرف دیکھنے کے لیے رکھا ہے، بدلا نہیں جا سکتا۔',
  'This item has been disposed. Its record is read-only.':
    'یہ سامان نکال دیا گیا ہے۔ اس کا ریکارڈ صرف دیکھا جا سکتا ہے۔',
  'Sent for approval. Nothing changes until an administrator approves it.':
    'منظوری کے لیے بھیج دیا گیا۔ ایڈمن کی منظوری تک کچھ نہیں بدلے گا۔',
  'Log repair': 'مرمت لکھیں',
  'Change status': 'حالت بدلیں',
  'Transfer': 'دوسری جگہ بھیجیں',
  'This item does not exist.': 'یہ سامان موجود نہیں۔',
  'Back to inventory': 'سامان کی فہرست پر واپس',
  '{count} repairs recently': 'حال ہی میں {count} بار مرمت',
  'Replacement candidate': 'بدلنے والا سامان',
  Locked: 'بند (لاک)',
  'Deleted': 'ہٹا دیا گیا',
  'QR code': 'QR کوڈ',
  'Scanning this code gives the asset ID.': 'یہ کوڈ اسکین کرنے سے سامان کا نمبر ملتا ہے۔',
  'Not rated': 'کنڈیشن نہیں لکھی',
  'Repairs logged': 'کتنی بار مرمت ہوئی',
  '{count} open': '{count} چل رہی ہے',
  'Total repair cost': 'مرمت کا کل خرچ',
  '{count} repairs recently — consider replacing this item.':
    'حال ہی میں {count} بار مرمت ہوئی — اس سامان کو بدلنے کا سوچیں۔',
  'Registered by': 'کس نے لکھا',
  'Registered on': 'کب لکھا گیا',

  // --- QR stickers ---
  'Print QR sticker': 'QR اسٹیکر پرنٹ کریں',
  'Print QR stickers': 'QR اسٹیکر پرنٹ کریں',
  '1 sticker.': '1 اسٹیکر۔',
  '{count} stickers.': '{count} اسٹیکر۔',
  'Each shows the QR code, asset ID, item name and department.':
    'ہر اسٹیکر پر QR کوڈ، سامان کا نمبر، نام اور شعبہ ہوتا ہے۔',
  'Sticker sheet': 'اسٹیکر کا کاغذ',
  '{count} per A4 sheet': 'ایک A4 کاغذ پر {count}',
  'Start at label': 'کس اسٹیکر سے شروع کریں',
  '1 = top-left, counted across then down (1–{perSheet}). Use this to finish a part-used sheet.':
    '1 = اوپر بائیں والا؛ پہلے دائیں طرف گنیں پھر نیچے (1–{perSheet})۔ آدھا استعمال ہوا کاغذ پورا کرنے کے لیے۔',
  'In the print dialog choose': 'پرنٹ کرتے وقت یہ چنیں:',
  'Actual size / 100%': 'Actual size / 100%',
  ', not “Fit to page”, or the stickers will not line up.':
    '، “Fit to page” نہیں، ورنہ اسٹیکر اپنی جگہ پر نہیں چھپیں گے۔',
  'Open PDF': 'PDF کھولیں',
  // editing, locking and deleting an item
  'Edit item': 'سامان کی تفصیل بدلیں',
  '{id} — correct the details and save.': '{id} — تفصیل ٹھیک کریں اور محفوظ کریں۔',
  'Category and its details': 'قسم اور اس کی تفصیل',
  'The asset ID stays the same even if the category changes.':
    'قسم بدلنے سے بھی سامان کا نمبر وہی رہتا ہے۔',
  'Condition and custodian': 'کنڈیشن اور ذمہ دار',
  'Now: {name}. Typing a name here replaces them.':
    'ابھی: {name}۔ یہاں نام لکھیں گے تو ان کی جگہ یہ نام آ جائے گا۔',
  'Status, department and location are not changed here. Use Change status or Transfer on the item page.':
    'حالت، شعبہ اور جگہ یہاں سے نہیں بدلتے۔ اس کے لیے سامان کے صفحے پر "حالت بدلیں" یا "دوسری جگہ بھیجیں" استعمال کریں۔',
  'Nothing changed yet.': 'ابھی کچھ نہیں بدلا۔',
  'Check this is not the same item registered twice. You can still save.':
    'دیکھ لیں کہ یہی سامان دو بار تو نہیں لکھا گیا۔ آپ پھر بھی محفوظ کر سکتے ہیں۔',
  'This record is locked by an administrator and cannot be edited.':
    'یہ ریکارڈ ایڈمن نے لاک کر دیا ہے، اسے بدلا نہیں جا سکتا۔',
  'You cannot edit this item.': 'آپ یہ سامان نہیں بدل سکتے۔',
  'Changes saved.': 'تبدیلی محفوظ ہو گئی۔',
  'The changes are saved. Check this is not the same item registered twice.':
    'تبدیلی محفوظ ہو گئی ہے۔ دیکھ لیں کہ یہی سامان دو بار تو نہیں لکھا گیا۔',
  Lock: 'لاک کریں',
  Unlock: 'لاک کھولیں',
  'Locked by an administrator: you can no longer edit this record.':
    'ایڈمن نے لاک کر دیا ہے: اب آپ یہ ریکارڈ نہیں بدل سکتے۔',
  'Locked: the person who registered it cannot edit it. Administrators still can.':
    'لاک ہے: جس نے یہ سامان لکھا تھا وہ اسے نہیں بدل سکتا۔ ایڈمن بدل سکتے ہیں۔',
  'Delete this item?': 'یہ سامان ہٹا دیں؟',
  'It will disappear from the inventory, the reports and the alerts. Nothing is destroyed: the record, its photos and its history are kept, and administrators can still open it.':
    'یہ سامان کی فہرست، رپورٹوں اور الرٹ سے ہٹ جائے گا۔ کچھ ضائع نہیں ہوتا: ریکارڈ، تصویریں اور پرانا حساب محفوظ رہتا ہے اور ایڈمن اسے کھول سکتے ہیں۔',
  'Deleting…': 'ہٹایا جا رہا ہے…',
  'Delete item': 'سامان ہٹائیں',
  // Shown wherever an item has no location (the owner, 2026-11-27).
  'Location not defined': 'جگہ طے نہیں',
}
