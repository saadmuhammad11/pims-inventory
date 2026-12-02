// Urdu for the 'admin' screens: categories and their fields, departments and
// locations, the import from a register, and the words around ANA.
// English text -> everyday Urdu. See lib/i18n/tr.ts.
export const admin: Record<string, string> = {
  'Name *': 'نام *',
  'e.g. Medical Equipment': 'مثلاً Medical Equipment',
  'Code *': 'کوڈ *',
  'e.g. MED': 'مثلاً MED',
  'Locked: {count} item(s) already have asset ids containing {code}.':
    'بدلا نہیں جا سکتا: {count} سامان کے نمبر میں پہلے سے {code} لگا ہے۔',
  '2-6 letters or digits. Becomes part of every asset id: {example}. It is locked once the first item is registered.':
    '2 سے 6 حروف یا ہندسے۔ یہ ہر سامان کے نمبر کا حصہ بنتا ہے: {example}۔ پہلا سامان لکھنے کے بعد یہ بدلا نہیں جا سکتا۔',
  Description: 'تفصیل',
  'Save changes': 'تبدیلی محفوظ کریں',
  'Create category': 'قسم بنائیں',
  'Deactivate category': 'قسم بند کریں',
  'Reactivate category': 'قسم دوبارہ چالو کریں',
  Deactivate: 'بند کریں',
  Reactivate: 'دوبارہ چالو کریں',
  'Deactivated': 'بند ہے',
  '{name} will no longer be offered when adding an item.':
    'نیا سامان لکھتے وقت {name} اب نظر نہیں آئے گی۔',
  'The {count} item(s) already in it keep their category, fields and asset ids.':
    'اس میں پہلے سے موجود {count} سامان کی قسم، خانے اور نمبر ویسے ہی رہیں گے۔',
  'You can reactivate it at any time.': 'آپ اسے کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  '{name} will be offered again when adding an item.':
    'نیا سامان لکھتے وقت {name} پھر سے نظر آئے گی۔',
  'Categories & fields': 'قسمیں اور خانے',
  'The kinds of item staff can register, and the extra details asked for each.':
    'عملہ کس کس قسم کا سامان لکھ سکتا ہے، اور ہر قسم کے لیے کون سی اضافی باتیں پوچھی جاتی ہیں۔',
  'Add category': 'نئی قسم',
  'No categories yet. Add the first one.': 'ابھی کوئی قسم نہیں۔ پہلی قسم بنائیں۔',
  '1 field': '1 خانہ',
  '{count} fields': '{count} خانے',
  '1 item': '1 سامان',
  '{count} items': '{count} سامان',
  'Fields & form preview': 'خانے اور فارم کا نمونہ',
  'Edit category': 'قسم بدلیں',
  'Deactivate field': 'خانہ بند کریں',
  'Reactivate field': 'خانہ دوبارہ چالو کریں',
  '{name} will disappear from the Add Item form.': '{name} نیا سامان لکھنے کے فارم سے ہٹ جائے گا۔',
  'Nothing is deleted. You can reactivate the field at any time.':
    'کچھ بھی مٹایا نہیں جاتا۔ آپ خانہ کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  'Nothing is deleted: the 1 item that has a value keep it. You can reactivate the field at any time.':
    'کچھ بھی مٹایا نہیں جاتا: جس 1 سامان میں یہ بات لکھی ہے اس میں لکھی رہے گی۔ آپ خانہ کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  'Nothing is deleted: the {count} items that have a value keep it. You can reactivate the field at any time.':
    'کچھ بھی مٹایا نہیں جاتا: جن {count} سامان میں یہ بات لکھی ہے ان میں لکھی رہے گی۔ آپ خانہ کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  '{name} will be shown in the Add Item form again, with the values {count} item(s) already hold.':
    '{name} نیا سامان لکھنے کے فارم میں پھر سے نظر آئے گا، اور {count} سامان میں پہلے سے لکھی باتیں بھی۔',
  '{name} will be shown in the Add Item form again.':
    '{name} نیا سامان لکھنے کے فارم میں پھر سے نظر آئے گا۔',
  Required: 'ضروری',
  'Move {label}. Drag, or use the up and down arrow keys.':
    '{label} کو آگے پیچھے کریں۔ کھینچیں، یا اوپر نیچے کے تیر والے بٹن دبائیں۔',
  'Drag to reorder': 'ترتیب بدلنے کے لیے کھینچیں',
  Hidden: 'چھپا ہوا',
  Fields: 'خانے',
  'drag to reorder': 'ترتیب بدلنے کے لیے کھینچیں',
  'Add field': 'نیا خانہ',
  'The new order was not saved.': 'نئی ترتیب محفوظ نہیں ہوئی۔',
  'No extra fields yet. Add what should be recorded for every {category} item.':
    'ابھی کوئی اضافی خانہ نہیں۔ جو بات ہر {category} سامان کے لیے لکھنی ہو وہ یہاں شامل کریں۔',
  'Edit field': 'خانہ بدلیں',
  'All categories': 'سب قسمیں',
  'This category does not exist.': 'یہ قسم موجود نہیں۔',
  'Code {code}': 'کوڈ {code}',
  deactivated: 'بند ہے',
  'These fields are asked for in addition to the standard details.':
    'یہ خانے عام تفصیل کے علاوہ پوچھے جاتے ہیں۔',
  'e.g. Radiology': 'مثلاً Radiology',
  'A short code, 2-10 letters, digits or dashes.': 'چھوٹا سا کوڈ: 2 سے 10 حروف، ہندسے یا ڈیش۔',
  'e.g. RAD': 'مثلاً RAD',
  'Create department': 'شعبہ بنائیں',
  'In {name}.': '{name} میں۔',
  'Block / building *': 'بلاک / عمارت *',
  'e.g. Block A': 'مثلاً Block A',
  'Floor *': 'منزل *',
  'Ward / unit': 'وارڈ / یونٹ',
  'e.g. Pharmacy, Medical Ward 3': 'مثلاً Pharmacy، Medical Ward 3',
  'The ward or unit this place is part of.': 'یہ جگہ کس وارڈ یا یونٹ کا حصہ ہے۔',
  'No unit': 'کوئی یونٹ نہیں',
  'e.g. Ground, 1, 2': 'مثلاً Ground، 1، 2',
  Room: 'کمرہ',
  'e.g. X-Ray Room 1': 'مثلاً X-Ray Room 1',
  'Leave empty for the floor as a whole (corridors, open wards).':
    'پوری منزل کے لیے خالی چھوڑ دیں (راہداری، کھلے وارڈ)۔',
  'Add location': 'نئی جگہ',
  'Deactivate department': 'شعبہ بند کریں',
  'Reactivate department': 'شعبہ دوبارہ چالو کریں',
  '{name} can no longer be chosen for new items, transfers or users. Items and users already in it stay as they are. You can reactivate it at any time.':
    '{name} اب نئے سامان، منتقلی یا یوزر کے لیے نہیں چنا جا سکے گا۔ اس میں پہلے سے موجود سامان اور یوزر ویسے ہی رہیں گے۔ آپ اسے کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  '{name} can be chosen again.': '{name} پھر سے چنا جا سکے گا۔',
  'Deactivate location': 'جگہ بند کریں',
  'Reactivate location': 'جگہ دوبارہ چالو کریں',
  '{name} can no longer be chosen. Items recorded there keep their location. You can reactivate it at any time.':
    '{name} اب نہیں چنی جا سکے گی۔ وہاں لکھے سامان کی جگہ وہی رہے گی۔ آپ اسے کسی بھی وقت دوبارہ چالو کر سکتے ہیں۔',
  'No locations yet for this department.': 'اس شعبے کی ابھی کوئی جگہ نہیں لکھی گئی۔',
  'Add department': 'نیا شعبہ',
  'Edit department': 'شعبہ بدلیں',
  'Edit location': 'جگہ بدلیں',
  'Departments & locations': 'شعبے اور جگہیں',
  'Who owns items, and the blocks, floors and rooms where items can be.':
    'سامان کس شعبے کا ہے، اور وہ بلاک، منزلیں اور کمرے جہاں سامان رکھا جا سکتا ہے۔',
  'No departments yet. Add the first one.': 'ابھی کوئی شعبہ نہیں۔ پہلا شعبہ بنائیں۔',
  'Hide locations': 'جگہیں چھپائیں',
  Locations: 'جگہیں',
  'Floor {floor}': 'منزل {floor}',
  'Import from a register': 'رجسٹر سے سامان لائیں',
  'Bring an existing Excel or CSV register into the inventory. Nothing is added until you have checked every row.':
    'پہلے سے بنا ہوا Excel یا CSV رجسٹر سامان کی فہرست میں لائیں۔ جب تک آپ ہر لائن دیکھ نہ لیں، کچھ شامل نہیں ہوتا۔',
  'Category *': 'قسم *',
  'Every row of the file becomes an item of this category. Import one category at a time.':
    'فائل کی ہر لائن اسی قسم کا ایک سامان بنتی ہے۔ ایک وقت میں ایک ہی قسم لائیں۔',
  'Select…': 'چنیں…',
  'File *': 'فائل *',
  'Choose another file': 'دوسری فائل چنیں',
  'Choose a file': 'فائل چنیں',
  'Excel (.xlsx) or CSV': 'Excel (.xlsx) یا CSV',
  'Titles, blank rows and merged headings above the table are fine. Old .xls files must be saved as .xlsx first.':
    'ٹیبل کے اوپر عنوان، خالی لائنیں اور ملے ہوئے خانے ہوں تو کوئی حرج نہیں۔ پرانی .xls فائل کو پہلے .xlsx میں محفوظ کریں۔',
  'Reading the file…': 'فائل پڑھی جا رہی ہے…',
  'Upload and continue': 'فائل بھیجیں اور آگے چلیں',
  'Choose a category first': 'پہلے قسم چنیں',
  'Blank template for {category}': '{category} کی خالی فائل',
  'Blank template': 'خالی فائل',
  'Recent uploads': 'حال ہی میں بھیجی گئی فائلیں',
  'Nothing has been uploaded yet.': 'ابھی تک کوئی فائل نہیں بھیجی گئی۔',
  '{count} imported': '{count} سامان آ گیا',
  'Not imported yet': 'ابھی سامان نہیں لایا گیا',
  'Match columns': 'کالم ملائیں',
  'Check rows': 'لائنیں دیکھیں',
  Done: 'ہو گیا',
  'Save this matching for next time': 'یہ ملاپ اگلی بار کے لیے محفوظ کریں',
  'e.g. Radiology register': 'مثلاً Radiology register',
  'Saved as “{name}”. It will be offered for the next {category} file.':
    '“{name}” کے نام سے محفوظ ہو گیا۔ اگلی {category} فائل پر یہ سامنے آئے گا۔',
  'Standard details': 'عام تفصیل',
  '{category} fields': '{category} کے خانے',
  Otherwise: 'اور',
  'The headings are in row': 'کالموں کے نام اس لائن میں ہیں',
  '{count} rows of data below it.': 'اس کے نیچے {count} لائنیں ہیں۔',
  'Row {row}:': 'لائن {row}:',
  '(empty)': '(خالی)',
  'Dates like 03/04/2021 mean': '03/04/2021 جیسی تاریخ کا مطلب',
  '3 April 2021 (day first)': '3 اپریل 2021 (پہلے دن)',
  '4 March 2021 (month first)': '4 مارچ 2021 (پہلے مہینہ)',
  'Used for every row, unless a column below is set to Department.':
    'ہر لائن کے لیے یہی شعبہ، جب تک نیچے کوئی کالم شعبے کا نہ ہو۔',
  'Taken from a column': 'کالم سے لیا جائے',
  'Optional. For rows with no location of their own.':
    'ضروری نہیں۔ ان لائنوں کے لیے جن میں اپنی جگہ نہیں لکھی۔',
  'Not set': 'نہیں چنی گئی',
  'Use a saved matching': 'محفوظ کیا ہوا ملاپ استعمال کریں',
  'Choose…': 'چنیں…',
  Columns: 'کالم',
  '{count} columns in the file': 'فائل میں {count} کالم ہیں',
  '{count} not recognised:': '{count} پہچانے نہیں گئے:',
  'add all to notes': 'سب نوٹ میں ڈال دیں',
  'ignore all': 'سب چھوڑ دیں',
  'Not recognised': 'پہچانا نہیں گیا',
  'e.g. {samples}': 'مثلاً {samples}',
  'No values': 'خالی ہے',
  'Where “{column}” goes': '“{column}” کہاں جائے',
  'Upload a different file': 'دوسری فائل بھیجیں',
  'Check the rows': 'لائنیں دیکھیں',
  Ready: 'تیار',
  'Check|import row': 'دیکھ لیں',
  'Cannot import': 'نہیں آ سکتی',
  '(no name)': '(نام نہیں)',
  'Row {row} of the file': 'فائل کی لائن {row}',
  Row: 'لائن',
  'Open {asset}': '{asset} کھولیں',
  'Back to the columns': 'واپس کالموں پر',
  'Checking every row…': 'ہر لائن دیکھی جا رہی ہے…',
  'Nothing has been imported yet.': 'ابھی تک کچھ شامل نہیں ہوا۔',
  'Of {rows} rows, {valid} are ready, {warnings} need a look and {errors} cannot be imported':
    '{rows} لائنوں میں سے {valid} تیار ہیں، {warnings} کو دیکھنا ہے اور {errors} نہیں آ سکتیں',
  '{count} match items already in the inventory':
    '{count} فہرست میں پہلے سے موجود سامان سے ملتی ہیں',
  'Show rows': 'لائنیں دکھائیں',
  'No rows of this kind.': 'ایسی کوئی لائن نہیں۔',
  'Page {page} of {pages}': 'صفحہ {page} / {pages}',
  'Import the rows marked “Check” as well': '“دیکھ لیں” والی لائنیں بھی لے آئیں',
  'Their values were read, but something about them is unusual.':
    'یہ پڑھ لی گئی ہیں، مگر ان میں کوئی بات عام سے ہٹ کر ہے۔',
  'Leave out rows that match an item already in the inventory':
    'جو لائنیں فہرست میں پہلے سے موجود سامان سے ملتی ہیں انہیں چھوڑ دیں',
  'Same manufacturer and serial number. Keeps a file uploaded twice from doubling up.':
    'وہی کمپنی اور وہی سیریل نمبر۔ اس سے ایک ہی فائل دو بار بھیجنے پر سامان دگنا نہیں ہوتا۔',
  'Preparing…': 'تیار ہو رہا ہے…',
  'Download the {count} rows that cannot be imported':
    'وہ {count} لائنیں ڈاؤن لوڈ کریں جو نہیں آ سکتیں',
  'Import 1 item': '1 سامان لے آئیں',
  'Import {count} items': '{count} سامان لے آئیں',
  'Import these items?': 'یہ سامان لے آئیں؟',
  '{count} item will be added to {category}, each with a new asset ID.':
    '{count} سامان {category} میں شامل ہو گا، ہر ایک کو نیا نمبر ملے گا۔',
  '{count} items will be added to {category}, each with a new asset ID.':
    '{count} سامان {category} میں شامل ہوں گے، ہر ایک کو نیا نمبر ملے گا۔',
  '{count} rows will be left out.': '{count} لائنیں چھوڑ دی جائیں گی۔',
  'This cannot be undone in one step: items are never deleted in bulk. Check a few rows above first if you are unsure.':
    'یہ ایک بٹن سے واپس نہیں ہو سکتا: سامان کبھی اکٹھا نہیں مٹایا جاتا۔ شک ہو تو پہلے اوپر چند لائنیں دیکھ لیں۔',
  'Importing…': 'سامان آ رہا ہے…',
  Import: 'فائل سے سامان لائیں',
  '1 item imported': '1 سامان آ گیا',
  '{count} items imported': '{count} سامان آ گئے',
  "Each has its own asset ID and is marked as imported. They have no photos yet: staff can find them under {path}, or by scanning the QR sticker, and add a photo from the item's page.":
    'ہر ایک کا اپنا نمبر ہے اور اس پر لکھا ہے کہ یہ فائل سے آیا ہے۔ ابھی ان کی تصویر نہیں: عملہ انہیں {path} میں، یا QR اسٹیکر اسکین کر کے ڈھونڈ سکتا ہے، اور سامان کے صفحے سے تصویر لگا سکتا ہے۔',
  'Inventory → Filters → How it was added': 'سامان کی فہرست ← فلٹر ← کیسے لکھا گیا',
  'Each has its own asset ID and is marked as imported: find them under {path}.':
    'ہر ایک کا اپنا نمبر ہے اور اس پر فائل سے لایا گیا لکھا ہے: یہ {path} میں ملیں گے۔',
  '1 row was left out': '1 لائن چھوڑ دی گئی',
  '{count} rows were left out': '{count} لائنیں چھوڑ دی گئیں',
  '{failed} with errors, {skipped} skipped (duplicates or held back). The report lists each with the reason; correct the cells and upload that same file.':
    '{failed} میں غلطی تھی، {skipped} چھوڑ دی گئیں (پہلے سے موجود یا روکی ہوئی)۔ رپورٹ میں ہر ایک کی وجہ لکھی ہے؛ خانے ٹھیک کر کے وہی فائل دوبارہ بھیجیں۔',
  'Download the error report': 'غلطیوں کی رپورٹ ڈاؤن لوڈ کریں',
  'See the imported items': 'آیا ہوا سامان دیکھیں',
  'Import another file': 'ایک اور فائل لائیں',
  'Into {category}': '{category} میں',
  'sheet “{sheet}”': 'شیٹ “{sheet}”',
  'Choose the column that holds the item name.': 'وہ کالم چنیں جس میں سامان کا نام ہے۔',
  'Choose a department column, or a department for all rows.':
    'شعبے کا کالم چنیں، یا سب لائنوں کے لیے ایک شعبہ۔',
  'More than one column is set to “{label}”.': 'ایک سے زیادہ کالم “{label}” پر لگے ہیں۔',
  '{name} is thinking…': '{name} سوچ رہی ہے…',
  'No answer arrived. Please try again.': 'جواب نہیں آیا۔ دوبارہ کوشش کریں۔',
  "Hi, I'm {name} 👋 Need a hand?": 'سلام، میں {name} ہوں 👋 کوئی مدد چاہیے؟',
  'Chat with {name}': '{name} سے بات کریں',
  '{name}, the assistant': '{name}، مددگار',
  'Knows the item you are looking at': 'جو سامان آپ دیکھ رہے ہیں اس کا پتا ہے',
  'Ask about the inventory or how to use the system':
    'سامان کے بارے میں یا سسٹم چلانے کا طریقہ پوچھیں',
  'Clear': 'صاف کریں',
  'Close the assistant': 'مددگار بند کریں',
  "Hi, I'm {name}. I can look things up in the inventory and explain how the system works. I can't change anything.":
    'سلام، میں {name} ہوں۔ میں سامان کی فہرست میں چیزیں ڈھونڈ سکتی ہوں اور بتا سکتی ہوں کہ سسٹم کیسے چلتا ہے۔ میں کچھ بدل نہیں سکتی۔',
  'Your question': 'آپ کا سوال',
  'Ask {name}…': '{name} سے پوچھیں…',
  Send: 'بھیجیں',
  Stop: 'روکیں',
  'Answers come from an AI model on this server. Check anything important.':
    'جواب اسی سرور پر چلنے والے AI ماڈل سے آتے ہیں۔ ضروری بات خود بھی دیکھ لیں۔',
  Text: 'لکھائی',
  Number: 'نمبر',
  'Choice from a list': 'فہرست میں سے ایک',
  'Yes / No': 'ہاں / نہیں',
  'Label *': 'خانے کا نام *',
  'e.g. Screen size (inches)': 'مثلاً Screen size (inches)',
  Key: 'کی (key)',
  'The name this value is stored under. It can never change.':
    'وہ نام جس کے نیچے یہ بات محفوظ ہوتی ہے۔ یہ کبھی نہیں بدل سکتا۔',
  'Made from the label. The name the value is stored under - permanent once the field is created.':
    'خانے کے نام سے بنتا ہے۔ اسی نام کے نیچے بات محفوظ ہوتی ہے - خانہ بننے کے بعد ہمیشہ یہی رہتا ہے۔',
  'Type': 'قسم',
  'Choices *': 'چننے کی چیزیں *',
  'One per line.': 'ہر لائن میں ایک۔',
  'Help text': 'مدد کی بات',
  'Shown under the input, and given to the AI as guidance.':
    'خانے کے نیچے دکھائی جاتی ہے، اور AI کو بھی سمجھانے کے لیے دی جاتی ہے۔',
  'e.g. Diagonal, in inches': 'مثلاً Diagonal, in inches',
  'AI may fill this in from photos': 'AI تصویر دیکھ کر یہ خانہ بھر سکتا ہے',
  'Staff still check every value before saving.':
    'عملہ محفوظ کرنے سے پہلے پھر بھی ہر بات دیکھتا ہے۔',
  'Could not check how many items use this field. Close and try again.':
    'یہ نہیں دیکھا جا سکا کہ کتنے سامان میں یہ خانہ بھرا ہے۔ بند کر کے دوبارہ کوشش کریں۔',
  '1 item already has a value for this field.': '1 سامان میں یہ خانہ پہلے سے بھرا ہے۔',
  '{count} items already have a value for this field.':
    '{count} سامان میں یہ خانہ پہلے سے بھرا ہے۔',
  'Their values will be converted from {from} to {to}.':
    'ان میں لکھی بات {from} سے {to} میں بدل دی جائے گی۔',
  'Removing {choices} is only possible if no item uses it.':
    '{choices} تبھی ہٹ سکتا ہے جب کسی سامان میں یہ چنا ہوا نہ ہو۔',
  'If even one value does not fit, nothing is changed and you will be told which.':
    'اگر ایک بھی بات فٹ نہ آئے تو کچھ نہیں بدلے گا اور آپ کو بتا دیا جائے گا کہ کون سی۔',
  'Most common now:': 'ابھی سب سے زیادہ:',
  'Yes, update the 1 item': 'ہاں، 1 سامان بدل دیں',
  'Yes, update the {count} items': 'ہاں، {count} سامان بدل دیں',
  Preview: 'نمونہ',
  Label: 'خانے کا نام',
  'Form preview': 'فارم کا نمونہ',
  'Add Item form preview': 'نیا سامان لکھنے کے فارم کا نمونہ',
  Phone: 'فون',
  Computer: 'کمپیوٹر',
  'Photos and the standard details (name, manufacturer, model, serial number, description) come first for every category.':
    'ہر قسم میں پہلے تصویریں اور عام تفصیل (نام، کمپنی، ماڈل، سیریل نمبر، تفصیل) آتی ہے۔',
  '{category} details': '{category} کی تفصیل',
  'No extra fields. Staff will be asked only for the standard details.':
    'کوئی اضافی خانہ نہیں۔ عملے سے صرف عام تفصیل پوچھی جائے گی۔',
  'Then: department and location, status and condition, purchase and warranty.':
    'پھر: شعبہ اور جگہ، حالت اور کنڈیشن، خریداری اور وارنٹی۔',
  'Try it out - nothing typed here is saved.': 'آزما کر دیکھیں - یہاں لکھا ہوا محفوظ نہیں ہوتا۔',
  // import that stopped part way
  'Stopped part way': 'درمیان میں رک گیا',
  'The import stopped after {count} rows. Those rows are in the inventory; continue to import the rest.':
    'امپورٹ {count} قطاروں کے بعد رک گیا۔ یہ قطاریں سامان کی فہرست میں آ چکی ہیں؛ باقی کے لیے جاری رکھیں۔',
  'Continue importing': 'امپورٹ جاری رکھیں',
  // activity log
  'Viewed photo': 'تصویر دیکھی',
  Scanned: 'اسکین کیا',
  Scans: 'اسکین',
  'Stock-takes': 'سامان کی گنتیاں',
  'Problem reports': 'خرابی کی اطلاعات',
  'Voided asset numbers': 'منسوخ شدہ سامان نمبر',

  // --- lists ---
  'Item names': 'سامان کے نام',
  'Standard names, so the same kind of item is always called the same.':
    'طے شدہ نام، تاکہ ایک جیسے سامان کا نام ہمیشہ ایک ہی ہو۔',
  Manufacturers: 'کمپنیاں',
  'Makes and brands.': 'بنانے والی کمپنیاں اور برانڈ۔',
  'Suppliers & contractors': 'بیچنے والے اور ٹھیکیدار',
  'Vendors, installers and maintenance contractors.':
    'بیچنے والے، لگانے والے اور مرمت کے ٹھیکیدار۔',
  'Funding sources': 'پیسے کہاں سے آئے',
  'Budget heads, grants and donors.': 'بجٹ ہیڈ، گرانٹ اور عطیہ دینے والے۔',
  'Hospital components': 'ہسپتال کے حصے',
  'The hospitals and units of PIMS; each department belongs to one.':
    'PIMS کے ہسپتال اور یونٹ؛ ہر شعبہ ان میں سے کسی ایک کا ہے۔',
  'Hospital component': 'ہسپتال کا حصہ',
  'The hospital or unit of PIMS this department belongs to.':
    'PIMS کا وہ ہسپتال یا یونٹ جس کا یہ شعبہ ہے۔',
  'e.g. Children Hospital': 'مثلاً Children Hospital',
  'Value *': 'نام *',
  'Spelled exactly as it should appear on every record.':
    'بالکل ویسے لکھیں جیسے ہر ریکارڈ پر نظر آنا چاہیے۔',
  Code: 'کوڈ',
  'The hospital’s own code for it, if any.': 'ہسپتال کا اپنا کوڈ، اگر ہو۔',
  'Any category': 'کوئی بھی قسم',
  'Other names': 'دوسرے نام',
  'Separated by commas. Typed on a form, they are saved as the value above.':
    'کاما لگا کر لکھیں۔ فارم میں یہ لکھا جائے تو اوپر والا نام محفوظ ہوگا۔',
  'Add to the list': 'فہرست میں ڈالیں',
  '{count} values in use are not on this list': '{count} نام استعمال میں ہیں جو اس فہرست میں نہیں',
  'Typed on items as “Other”. Add the right ones to the list; correct misspellings on the items.':
    'یہ سامان پر "دوسرا" کے طور پر لکھے گئے۔ صحیح ناموں کو فہرست میں ڈالیں؛ غلط ہجے سامان پر ٹھیک کریں۔',
  '({count} items)': '({count} سامان)',
  Lists: 'فہرستیں',
  'The choices forms offer: item names, makes, suppliers, funding sources and hospital components.':
    'فارم میں چننے کے لیے نام: سامان کے نام، کمپنیاں، بیچنے والے، پیسے کہاں سے آئے اور ہسپتال کے حصے۔',
  'Add a value': 'نیا نام ڈالیں',
  'This list is empty. Add the first value.': 'یہ فہرست خالی ہے۔ پہلا نام ڈالیں۔',
  'Also: {names}': 'دوسرے نام: {names}',
  'Edit value': 'نام بدلیں',
  'Deactivate value': 'نام بند کریں',
  'Reactivate value': 'نام دوبارہ چالو کریں',
  '{value} will no longer be offered on forms. Items that have it keep it.':
    '{value} اب فارم میں نظر نہیں آئے گا۔ جن سامان پر یہ لکھا ہے، ان پر رہے گا۔',
  '{value} will be offered on forms again.': '{value} فارم میں پھر سے نظر آئے گا۔',
}
