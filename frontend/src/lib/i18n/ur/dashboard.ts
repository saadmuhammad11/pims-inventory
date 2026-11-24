// Urdu for the 'dashboard' screens: the dashboard and its charts, Reports,
// the activity log, Users / My team, and the device set-up page.
// English text -> everyday Urdu. See lib/i18n/tr.ts.
//
// On the set-up page the names a person has to find on the phone or computer
// (Settings, Install, CA certificate, ...) stay as the device shows them.
export const dashboard: Record<string, string> = {
  // --- dashboard: greeting and headline figures ---
  'Good morning': 'صبح بخیر',
  'Good afternoon': 'السلام علیکم',
  'Good evening': 'شام بخیر',
  'No earlier figure': 'پہلے کا کوئی ریکارڈ نہیں',
  'No change since {since}': '{since} سے کوئی فرق نہیں',
  up: 'زیادہ',
  down: 'کم',
  '{count} since {since}': '{since} سے {count}',
  'Not rated': 'کنڈیشن نہیں لکھی',
  Manager: 'مینیجر',
  Staff: 'عملہ',
  Admin: 'ایڈمن',
  'You belong to the {name} department': 'آپ کا شعبہ: {name}',
  'You are not assigned to a department yet. Ask an administrator.':
    'آپ کو ابھی کوئی شعبہ نہیں دیا گیا۔ ایڈمن سے کہیں۔',
  'Showing {name} items only': 'صرف {name} کا سامان دکھایا جا رہا ہے',
  'Showing no items only': 'کوئی سامان نہیں دکھایا جا رہا',
  'Add item': 'نیا سامان لکھیں',
  'All departments': 'سب شعبے',
  'No department': 'کوئی شعبہ نہیں',
  'All categories': 'سب قسمیں',
  'Total assets': 'کل سامان',
  'In use': 'استعمال میں',
  'Under repair': 'مرمت میں',
  'Due in 30 days': '30 دن میں',
  'plus {count} overdue': 'اور {count} کی تاریخ گزر چکی',
  'Nothing overdue': 'کسی کی تاریخ نہیں گزری',
  'Replacement candidates': 'بدلنے کے قابل سامان',
  'Repaired often or in poor condition': 'بار بار مرمت ہوا یا حالت خراب ہے',
  'Loading the dashboard…': 'پہلا صفحہ کھل رہا ہے…',

  // --- dashboard: cards ---
  'Assets by status': 'حالت کے حساب سے سامان',
  'Where every item on record stands today.': 'آج ہر سامان کس حالت میں ہے۔',
  'No items yet. Register the first one from Add item.':
    'ابھی کوئی سامان نہیں۔ "نیا سامان لکھیں" سے پہلا سامان درج کریں۔',
  assets: 'سامان',
  'Condition overview': 'سامان کی کنڈیشن',
  'Items in service by condition rating, worst to best.':
    'چلتا ہوا سامان، سب سے خراب سے سب سے اچھے تک۔',
  'No items have a condition rating yet. Rate them when registering.':
    'ابھی کسی سامان کی کنڈیشن نہیں لکھی گئی۔ سامان درج کرتے وقت لکھیں۔',
  'Average condition': 'اوسط کنڈیشن',
  '{count} rated': '{count} کی کنڈیشن لکھی ہے',
  '{count} not rated': '{count} کی نہیں لکھی',
  'Needs attention': 'دیکھنا ضروری ہے',
  'Warranty, calibration, maintenance contract and service dates, most urgent first.':
    'وارنٹی، کیلیبریشن، سروس کے ٹھیکے اور سروس کی تاریخیں، سب سے ضروری پہلے۔',
  'All alerts': 'سب الرٹ',
  'Nothing is due in the next 90 days.': 'اگلے 90 دن میں کوئی کام نہیں آ رہا۔',
  '{count} more in Alerts': 'الرٹ میں {count} اور',
  '{count} more due': '{count} اور باقی',
  'Overdue': 'تاریخ گزر چکی',
  'Within 30 days': '30 دن کے اندر',
  'Within 90 days': '90 دن کے اندر',
  '1 repair': '1 مرمت',
  '{count} repairs': '{count} مرمتیں',
  'Repair cost over time': 'مرمت کا خرچ',
  'What repairs cost each month, last 12 months.': 'پچھلے 12 مہینوں میں ہر مہینے مرمت کا خرچ۔',
  'No repairs logged yet. Use Log repair on an item when something breaks.':
    'ابھی کوئی مرمت نہیں لکھی گئی۔ کچھ خراب ہو تو اس سامان پر مرمت درج کریں۔',
  'Repaired often': 'بار بار مرمت',
  'Poor condition': 'حالت خراب',
  'Costly repairs and replacement candidates': 'مہنگی مرمت اور بدلنے کے قابل سامان',
  'Items costing the most to keep running, and the {count} flagged for replacement.':
    'جس سامان کو چلانے پر سب سے زیادہ خرچ آ رہا ہے، اور {count} جو بدلنے کے قابل ہیں۔',
  'No repairs logged and nothing flagged for replacement yet.':
    'ابھی کوئی مرمت نہیں لکھی گئی اور کوئی سامان بدلنے کے قابل نہیں۔',
  Item: 'سامان',
  'Repairs': 'مرمت',
  'Repair cost': 'مرمت کا خرچ',
  Condition: 'کنڈیشن',
  Flag: 'نشان',
  'Recently added': 'نیا درج کیا گیا سامان',
  'The newest items on record.': 'سب سے نیا درج کیا گیا سامان۔',
  Inventory: 'سامان کی فہرست',
  'No photo yet': 'ابھی تصویر نہیں',
  'Assets by department': 'شعبے کے حساب سے سامان',
  'Which departments hold the most.': 'کس شعبے کے پاس سب سے زیادہ سامان ہے۔',
  'No items yet.': 'ابھی کوئی سامان نہیں۔',
  'Assets by category': 'قسم کے حساب سے سامان',
  'What this department holds.': 'اس شعبے کے پاس کیا کیا ہے۔',
  'Deleted items are never counted. Figures as of {date}.':
    'ہٹایا گیا سامان گنتی میں نہیں آتا۔ یہ گنتی {date} کی ہے۔',
  'Export or print reports': 'رپورٹ نکالیں یا پرنٹ کریں',

  // --- dashboard: area checks card ---
  'Sent today': 'آج بھیجی گئیں',
  '{sent} of {asked}, {open} still open': '{asked} میں سے {sent}، {open} ابھی باقی',
  '{sent} of {asked}': '{asked} میں سے {sent}',
  '{open} still open': '{open} ابھی باقی',
  'No round has closed yet': 'ابھی کوئی شفٹ پوری نہیں ہوئی',
  'Open critical issues': 'بہت ضروری مسئلے',
  '{count} open in all': 'کل {count} مسئلے باقی',
  'Overdue issues': 'دیر سے پڑے مسئلے',
  'past their due date': 'جن کی تاریخ گزر چکی',
  'Waiting for review': 'جانچ کے انتظار میں',
  'flags to confirm or reject': 'ٹھیک یا غلط بتانا باقی ہے',
  'Area checks': 'جگہ کی تصویریں',
  'Today’s checks and the issues they have raised.': 'آج کی تصویریں اور ان سے نکلے مسئلے۔',
  'Review queue': 'تصویروں کی جانچ',
  'Open issues by group': 'باقی مسئلے، قسم کے حساب سے',
  'Keeps coming back (30 days)': 'بار بار ہونے والے مسئلے (30 دن)',
  'Nothing has recurred.': 'کوئی مسئلہ دوبارہ نہیں ہوا۔',

  // --- charts ---
  'Condition {rating}: 1 item': 'کنڈیشن {rating}: 1 سامان',
  'Condition {rating}: {count} items': 'کنڈیشن {rating}: {count} سامان',
  'Condition {rating}/10 · 1 item': 'کنڈیشن {rating}/10 · 1 سامان',
  'Condition {rating}/10 · {count} items': 'کنڈیشن {rating}/10 · {count} سامان',
  '1 · needs replacing': '1 · بدلنا پڑے گا',
  '10 · new': '10 · بالکل نیا',
  '{count} months. Highest: {value}': '{count} مہینے۔ سب سے زیادہ: {value}',

  // --- reports ---
  Reports: 'رپورٹیں',
  'Printable registers and exports. Every file records when it was generated and by whom.':
    'پرنٹ ہونے والے رجسٹر اور فائلیں۔ ہر فائل پر لکھا ہوتا ہے کہ کب اور کس نے نکالی۔',
  'Preparing…': 'تیار ہو رہا ہے…',
  'Asset register': 'سامان کا رجسٹر',
  'Download PDF': 'PDF ڈاؤن لوڈ کریں',
  'Download Excel': 'Excel ڈاؤن لوڈ کریں',
  'Every item on record in asset ID order, whatever its status, with purchase cost totalled.':
    'ہر درج سامان، سامان کے نمبر کی ترتیب سے، چاہے کسی بھی حالت میں ہو، اور خریداری کی کل قیمت۔',
  'Department-wise inventory': 'شعبے کے حساب سے سامان',
  'What each department holds, one department per page with its own total. Disposed items are left out.':
    'ہر شعبے کے پاس کیا ہے، ہر شعبہ الگ صفحے پر اپنی گنتی کے ساتھ۔ نکالا گیا سامان شامل نہیں۔',
  'Condemned and disposed register': 'ناکارہ اور نکالے گئے سامان کا رجسٹر',
  'Items written off, with the date, the reason and who authorised it.':
    'جو سامان ختم کیا گیا، تاریخ، وجہ اور اجازت دینے والے کے نام کے ساتھ۔',
  'Repair history': 'مرمت کا ریکارڈ',
  From: 'کب سے',
  To: 'کب تک',
  'Every repair in the period with cost and downtime totals. Leave the dates empty for all repairs.':
    'ان تاریخوں کے بیچ ہر مرمت، خرچ اور بند رہنے کے وقت کے ساتھ۔ سب مرمتوں کے لیے تاریخیں خالی چھوڑ دیں۔',
  'Inventory spreadsheet': 'سامان کی Excel فائل',
  "One row per item with every detail, including each category's own fields as columns. For a narrower list, filter the {inventory} and use Export there.":
    'ہر سامان ایک لائن میں پوری تفصیل کے ساتھ، ہر قسم کے اپنے خانے بھی۔ چھوٹی فہرست چاہیے تو {inventory} میں چھانٹ کر وہیں سے فائل نکالیں۔',
  inventory: 'سامان کی فہرست',
  'PDFs are A4 landscape. Large registers can take a little while to prepare.':
    'PDF فائلیں A4 چوڑے صفحے پر بنتی ہیں۔ بڑے رجسٹر بننے میں تھوڑا وقت لگ سکتا ہے۔',
  'The file could not be generated. Please try again.': 'فائل نہیں بن سکی۔ دوبارہ کوشش کریں۔',

  // --- activity log ---
  'Activity log': 'کام کا ریکارڈ',
  'Everything anyone has done in the system, newest first. Entries are recorded automatically and can never be edited or removed. Only administrators can see this page.':
    'سسٹم میں جس نے جو کچھ کیا، سب سے نیا پہلے۔ یہ ریکارڈ خود بنتا ہے اور اسے نہ بدلا جا سکتا ہے نہ ہٹایا۔ یہ صفحہ صرف ایڈمن دیکھ سکتے ہیں۔',
  'Not signed in': 'لاگ اِن نہیں تھا',
  System: 'سسٹم',
  Field: 'خانہ',
  Before: 'پہلے',
  After: 'بعد میں',
  'Entry #{id}': 'اندراج نمبر {id}',
  request: 'درخواست',
  'Person': 'نام',
  Everyone: 'سب لوگ',
  Action: 'کام',
  'Any action': 'کوئی بھی کام',
  About: 'کس بارے میں',
  Anything: 'کچھ بھی',
  '1 entry': '1 اندراج',
  '{count} entries': '{count} اندراج',
  'Clear filters': 'چھانٹ ہٹائیں',
  'Loading the activity log…': 'کام کا ریکارڈ کھل رہا ہے…',
  'Nothing matches these filters.': 'اس چھانٹ میں کچھ نہیں ملا۔',
  'Nothing has been recorded yet.': 'ابھی تک کچھ درج نہیں ہوا۔',
  When: 'کب',
  Who: 'کس نے',
  'What happened': 'کیا ہوا',
  'Open item': 'سامان کھولیں',
  Hide: 'چھپائیں',
  Details: 'تفصیل',
  Pagination: 'صفحے',
  Newer: 'نئے',
  Older: 'پرانے',
  'Page {page} of {pages}': 'صفحہ {page} / {pages}',
  Added: 'شامل کیا',
  Changed: 'بدلا',
  'Deleted': 'ہٹا دیا گیا',
  'Signed in': 'لاگ اِن',
  'Signed out': 'لاگ آؤٹ',
  'Failed sign-in': 'لاگ اِن نہیں ہو سکا',
  Download: 'ڈاؤن لوڈ',
  Assistant: 'اسسٹنٹ',
  Items: 'سامان',
  Photos: 'تصویریں',
  'Status changes': 'حالت کی تبدیلیاں',
  'Transfers': 'منتقلی',
  'Requests and approvals': 'درخواستیں اور منظوریاں',
  'User accounts and sign-ins': 'یوزر اور لاگ اِن',
  'Reports and downloads': 'رپورٹیں اور ڈاؤن لوڈ',
  Alerts: 'الرٹ',
  Categories: 'قسمیں',
  'Category fields': 'قسم کے خانے',
  Departments: 'شعبے',
  Locations: 'جگہیں',

  // --- users / my team ---
  Users: 'یوزر',
  'My team': 'میری ٹیم',
  'Who can sign in, and what they can do.': 'کون لاگ اِن کر سکتا ہے اور کیا کر سکتا ہے۔',
  'The staff of {department}. You can add staff, reset passwords and deactivate accounts.':
    '{department} کا عملہ۔ آپ نیا عملہ شامل کر سکتے ہیں، پاس ورڈ بدل سکتے ہیں اور اکاؤنٹ بند کر سکتے ہیں۔',
  'your department': 'آپ کا شعبہ',
  Role: 'کردار',
  'You cannot change your own role.': 'آپ اپنا کردار خود نہیں بدل سکتے۔',
  'Manager (one per department)': 'مینیجر (ہر شعبے میں ایک)',
  'Full name': 'پورا نام',
  Username: 'یوزر نیم',
  'Letters, numbers, dot, dash and underscore.': 'انگریزی حروف، ہندسے، نقطہ، ڈیش اور انڈر سکور۔',
  'Email (optional)': 'ای میل (ضروری نہیں)',
  'Initial password': 'پہلا پاس ورڈ',
  'At least 8 characters. Give it to the user and ask them to change it.':
    'کم از کم 8 حروف۔ یوزر کو بتا دیں اور کہیں کہ اسے بدل لے۔',
  'They will join your department as staff.': 'یہ آپ کے شعبے میں عملے کے طور پر شامل ہوں گے۔',
  'Create user': 'یوزر بنائیں',
  'Save changes': 'تبدیلی محفوظ کریں',
  'New password': 'نیا پاس ورڈ',
  'At least 8 characters.': 'کم از کم 8 حروف۔',
  'Reset password': 'پاس ورڈ بدلیں',
  'Set a new password for {name}. They will be signed out on all devices.':
    '{name} کے لیے نیا پاس ورڈ رکھیں۔ وہ ہر فون اور کمپیوٹر سے لاگ آؤٹ ہو جائیں گے۔',
  '{name} will be signed out immediately and will not be able to sign in. Their records and history are kept. You can reactivate them at any time.':
    '{name} فوراً لاگ آؤٹ ہو جائیں گے اور لاگ اِن نہیں کر سکیں گے۔ ان کا ریکارڈ محفوظ رہے گا۔ آپ جب چاہیں انہیں دوبارہ چالو کر سکتے ہیں۔',
  '{name} will be able to sign in again with their existing password.':
    '{name} اپنے پرانے پاس ورڈ سے دوبارہ لاگ اِن کر سکیں گے۔',
  'Deactivate user': 'یوزر بند کریں',
  'Reactivate user': 'یوزر دوبارہ چالو کریں',
  'Deactivated': 'بند ہے',
  'You (manager)': 'آپ (مینیجر)',
  'You cannot deactivate yourself': 'آپ اپنا اکاؤنٹ خود بند نہیں کر سکتے',
  'Only an administrator can reactivate this account':
    'یہ اکاؤنٹ صرف ایڈمنسٹریٹر دوبارہ چالو کر سکتا ہے',
  Deactivate: 'بند کریں',
  Reactivate: 'دوبارہ چالو کریں',
  'Add user': 'نیا یوزر',
  'Edit user': 'یوزر بدلیں',
  'Change access': 'رسائی بدلیں',
  'Search name or username': 'نام یا یوزر نیم تلاش کریں',
  'Search users': 'یوزر تلاش کریں',
  'No users match “{search}”.': '“{search}” سے کوئی یوزر نہیں ملا۔',

  // --- set up this device ---
  Language: 'زبان',
  'Set up this device': 'اس فون یا کمپیوٹر کو تیار کریں',
  'PIMS Inventory · secure connection': 'PIMS Inventory · محفوظ کنکشن',
  'This server uses a certificate that phones and computers already trust. There is nothing to install on this device.':
    'اس سرور کا سرٹیفکیٹ فون اور کمپیوٹر پہلے ہی مانتے ہیں۔ یہاں کچھ انسٹال نہیں کرنا۔',
  'If your browser still shows a warning, check that the address is typed exactly as your administrator gave it, and that the device’s date and time are right.':
    'اگر براؤزر پھر بھی وارننگ دکھائے تو دیکھیں کہ ایڈریس بالکل ویسا لکھا ہے جیسا ایڈمن نے دیا تھا، اور فون یا کمپیوٹر کی تاریخ اور وقت ٹھیک ہیں۔',
  'Checking this device…': 'جانچ ہو رہی ہے…',
  'This device trusts the certificate. Nothing more to do here.':
    'یہ فون یا کمپیوٹر سرٹیفکیٹ کو مانتا ہے۔ یہاں اور کچھ نہیں کرنا۔',
  'This device does not trust the certificate yet. Follow the steps for your device below.':
    'یہ فون یا کمپیوٹر ابھی سرٹیفکیٹ کو نہیں مانتا۔ نیچے اپنے فون یا کمپیوٹر کے لیے لکھے قدم پورے کریں۔',
  'This browser cannot check by itself. If it shows no warning beside the address, the certificate is trusted.':
    'یہ براؤزر خود جانچ نہیں کر سکتا۔ اگر ایڈریس کے ساتھ کوئی وارننگ نہیں تو سرٹیفکیٹ ٹھیک ہے۔',
  'Why this is needed': 'یہ کیوں ضروری ہے',
  'PIMS Inventory runs on a server inside the hospital. The connection to it is encrypted with a certificate the hospital issued itself, so each phone and computer has to be told **once** to trust it.':
    'PIMS Inventory ہسپتال کے اندر ایک سرور پر چلتا ہے۔ اس کا کنکشن ہسپتال کے اپنے بنائے سرٹیفکیٹ سے محفوظ ہے، اس لیے ہر فون اور کمپیوٹر کو **ایک بار** بتانا پڑتا ہے کہ اسے مان لے۔',
  '**Tapping “Advanced” and “Proceed anyway” is not enough.** The pages will open, but the browser refuses to start the app’s background service on a site with a certificate error - so the app cannot be installed and **notifications cannot be turned on** until the certificate is trusted on this device.':
    '**صرف “Advanced” اور “Proceed anyway” دبانا کافی نہیں۔** صفحے کھل جائیں گے، لیکن سرٹیفکیٹ کی خرابی والی سائٹ پر براؤزر ایپ کی پیچھے چلنے والی سروس شروع نہیں کرتا - اس لیے جب تک یہ فون یا کمپیوٹر سرٹیفکیٹ کو نہ مانے، ایپ انسٹال نہیں ہو سکتی اور **پیغامات چالو نہیں ہو سکتے**۔',
  'Download the certificate': 'سرٹیفکیٹ ڈاؤن لوڈ کریں',
  'Name shown while installing': 'انسٹال کرتے وقت یہ نام نظر آئے گا',
  'Fingerprint (SHA-256) - should match what your device shows':
    'فنگر پرنٹ (SHA-256) - یہ وہی ہونا چاہیے جو آپ کا فون یا کمپیوٹر دکھائے',
  'Addresses it covers': 'یہ ان ایڈریس کے لیے ہے',
  'The file is the public half of the certificate and is safe to share. Only install it on devices used for hospital work.':
    'یہ فائل سرٹیفکیٹ کا کھلا حصہ ہے اور کسی کو دینے میں کوئی خطرہ نہیں۔ اسے صرف ہسپتال کے کام والے فون اور کمپیوٹر پر انسٹال کریں۔',
  'Install it on your device': 'اپنے فون یا کمپیوٹر پر انسٹال کریں',
  'This device': 'یہ فون / کمپیوٹر',
  'Go to sign-in': 'لاگ اِن پر جائیں',

  'Android phone or tablet': 'اینڈرائیڈ فون یا ٹیبلٹ',
  'Tap **Download the certificate** above. Chrome saves `{file}` in **Downloads**. (Tapping the downloaded file does not install it - Android only installs this kind of certificate from Settings.)':
    'اوپر **سرٹیفکیٹ ڈاؤن لوڈ کریں** دبائیں۔ Chrome فائل `{file}` کو **Downloads** میں رکھ دیتا ہے۔ (ڈاؤن لوڈ کی ہوئی فائل دبانے سے یہ انسٹال نہیں ہوتی - اینڈرائیڈ ایسا سرٹیفکیٹ صرف Settings سے انسٹال کرتا ہے۔)',
  'Open the phone’s **Settings** and search for **CA certificate**. Or go there by hand:':
    'فون کی **Settings** کھولیں اور **CA certificate** تلاش کریں۔ یا خود وہاں جائیں:',
  'Pixel and most phones: **Security & privacy** > **More security & privacy** > **Encryption & credentials** > **Install a certificate** > **CA certificate**':
    'Pixel اور زیادہ تر فون: **Security & privacy** > **More security & privacy** > **Encryption & credentials** > **Install a certificate** > **CA certificate**',
  'Samsung: **Security and privacy** > **More security settings** > **Install from device storage** > **CA certificate**':
    'Samsung: **Security and privacy** > **More security settings** > **Install from device storage** > **CA certificate**',
  'Android warns that your data will not be private. Tap **Install anyway** and confirm with your PIN, pattern or fingerprint.':
    'اینڈرائیڈ خبردار کرے گا کہ آپ کا ڈیٹا پرائیویٹ نہیں رہے گا۔ **Install anyway** دبائیں اور اپنے PIN، پیٹرن یا فنگر پرنٹ سے تصدیق کریں۔',
  'Choose `{file}` from **Downloads**. Android says “CA certificate installed”.':
    '**Downloads** میں سے `{file}` چنیں۔ اینڈرائیڈ “CA certificate installed” دکھائے گا۔',
  'Close Chrome completely (swipe it away in the recent-apps view), open it again and reload this page. The check at the top should turn green.':
    'Chrome پوری طرح بند کریں (کھلی ایپس کی فہرست میں اسے سرکا کر ہٹا دیں)، دوبارہ کھولیں اور یہ صفحہ دوبارہ کھولیں۔ اوپر والی پٹی ہری ہو جانی چاہیے۔',
  'To have the app on the home screen: Chrome menu (⋮) > **Add to Home screen** > **Install**.':
    'ایپ کو ہوم اسکرین پر لانے کے لیے: Chrome کا مینو (⋮) > **Add to Home screen** > **Install**۔',

  'iPhone or iPad': 'آئی فون یا آئی پیڈ',
  'Open this page in **Safari** (not Chrome) and tap **Download the certificate** above. Safari says “This website is trying to download a configuration profile” - tap **Allow**, then **Close**.':
    'یہ صفحہ **Safari** میں کھولیں (Chrome میں نہیں) اور اوپر **سرٹیفکیٹ ڈاؤن لوڈ کریں** دبائیں۔ Safari کہے گا “This website is trying to download a configuration profile” - **Allow** دبائیں، پھر **Close**۔',
  'Open **Settings**. Tap **Profile Downloaded** near the top (or **General** > **VPN & Device Management**), tap the profile, then **Install**. Enter your passcode and tap **Install** twice more.':
    '**Settings** کھولیں۔ اوپر کے پاس **Profile Downloaded** دبائیں (یا **General** > **VPN & Device Management**)، پروفائل دبائیں، پھر **Install**۔ اپنا پاس کوڈ لکھیں اور دو بار اور **Install** دبائیں۔',
  '**Do not skip this step.** Go to **Settings** > **General** > **About** > **Certificate Trust Settings** (at the very bottom). Under “Enable full trust for root certificates”, switch **on** the entry that starts with “mkcert”, and tap **Continue**. Until this switch is on, the iPhone does not trust the certificate even though it is installed.':
    '**یہ قدم نہ چھوڑیں۔** **Settings** > **General** > **About** > **Certificate Trust Settings** پر جائیں (بالکل نیچے)۔ “Enable full trust for root certificates” کے نیچے “mkcert” سے شروع ہونے والے نام کا بٹن **on** کریں اور **Continue** دبائیں۔ جب تک یہ بٹن آن نہ ہو، آئی فون سرٹیفکیٹ کو نہیں مانتا چاہے وہ انسٹال ہو چکا ہو۔',
  'Return to Safari and reload this page. The check at the top should turn green.':
    'Safari میں واپس آئیں اور یہ صفحہ دوبارہ کھولیں۔ اوپر والی پٹی ہری ہو جانی چاہیے۔',
  'For notifications: tap the **Share** button (the square with an arrow pointing up) > **Add to Home Screen** > **Add**. Open **PIMS Inventory** from the Home Screen, sign in, and tap **Turn on notifications**. An iPhone only allows notifications for web apps that were added to the Home Screen (iOS 16.4 or later).':
    'پیغامات کے لیے: **Share** کا بٹن دبائیں (ڈبہ جس میں اوپر کو تیر ہے) > **Add to Home Screen** > **Add**۔ ہوم اسکرین سے **PIMS Inventory** کھولیں، لاگ اِن کریں اور **Turn on notifications** دبائیں۔ آئی فون صرف اسی ویب ایپ کے پیغامات آنے دیتا ہے جو ہوم اسکرین پر لگائی گئی ہو (iOS 16.4 یا اس سے نیا)۔',

  'Windows PC': 'ونڈوز کمپیوٹر',
  'Click **Download the certificate** above and open the downloaded file `{file}` (if the browser warns about the file type, choose **Keep**). Windows may ask “Do you want to open this file?” - click **Open**.':
    'اوپر **سرٹیفکیٹ ڈاؤن لوڈ کریں** دبائیں اور ڈاؤن لوڈ ہوئی فائل `{file}` کھولیں (اگر براؤزر فائل کی قسم پر خبردار کرے تو **Keep** چنیں)۔ ونڈوز پوچھ سکتا ہے “Do you want to open this file?” - **Open** دبائیں۔',
  'Click **Install Certificate…**': '**Install Certificate…** دبائیں',
  'Choose **Current User** (or **Local Machine** to cover every user of this PC - needs an administrator) and click **Next**.':
    '**Current User** چنیں (یا **Local Machine** تاکہ اس کمپیوٹر کے ہر یوزر کے لیے ہو جائے - اس کے لیے ایڈمن چاہیے) اور **Next** دبائیں۔',
  'Choose **Place all certificates in the following store**, click **Browse…**, pick **Trusted Root Certification Authorities**, then **OK** > **Next** > **Finish**.':
    '**Place all certificates in the following store** چنیں، **Browse…** دبائیں، **Trusted Root Certification Authorities** چنیں، پھر **OK** > **Next** > **Finish**۔',
  'Windows shows a security warning with the certificate’s thumbprint. Click **Yes**.':
    'ونڈوز سرٹیفکیٹ کے تھمب پرنٹ کے ساتھ سکیورٹی وارننگ دکھائے گا۔ **Yes** دبائیں۔',
  'Close every Chrome or Edge window, open the browser again and reload this page. The check at the top should turn green.':
    'Chrome یا Edge کی ہر ونڈو بند کریں، براؤزر دوبارہ کھولیں اور یہ صفحہ دوبارہ کھولیں۔ اوپر والی پٹی ہری ہو جانی چاہیے۔',
  'Firefox keeps its own list: **Settings** > **Privacy & Security** > **Certificates** > **View Certificates…** > **Authorities** > **Import…**, choose the file and tick **Trust this CA to identify websites**.':
    'Firefox کی اپنی فہرست ہوتی ہے: **Settings** > **Privacy & Security** > **Certificates** > **View Certificates…** > **Authorities** > **Import…**، فائل چنیں اور **Trust this CA to identify websites** پر نشان لگائیں۔',

  'Linux PC': 'لینکس کمپیوٹر',
  'Chrome, Chromium and Edge on Linux have their own certificate list. Either way works:':
    'لینکس پر Chrome، Chromium اور Edge کی اپنی سرٹیفکیٹ فہرست ہوتی ہے۔ دونوں میں سے کوئی بھی طریقہ چلے گا:',
  'Click **Download the certificate** above; the file `{file}` lands in `~/Downloads`.':
    'اوپر **سرٹیفکیٹ ڈاؤن لوڈ کریں** دبائیں؛ فائل `{file}` `~/Downloads` میں آ جائے گی۔',
  '**In the browser:** open `chrome://certificate-manager` (or **Settings** > **Privacy and security** > **Security** > **Manage certificates**). Under **Custom** > **Installed by you** > **Trusted Certificates** click **Import** and choose the file. Older versions: **Authorities** > **Import**, and tick **Trust this certificate for identifying websites**.':
    '**براؤزر میں:** `chrome://certificate-manager` کھولیں (یا **Settings** > **Privacy and security** > **Security** > **Manage certificates**)۔ **Custom** > **Installed by you** > **Trusted Certificates** کے نیچے **Import** دبائیں اور فائل چنیں۔ پرانے ورژن میں: **Authorities** > **Import**، اور **Trust this certificate for identifying websites** پر نشان لگائیں۔',
  '**Or in a terminal** (Debian / Ubuntu; needs the package `libnss3-tools`):':
    '**یا ٹرمینل میں** (Debian / Ubuntu؛ اس کے لیے پیکج `libnss3-tools` چاہیے):',
  'Close every browser window, open the browser again and reload this page. The check at the top should turn green.':
    'براؤزر کی ہر ونڈو بند کریں، براؤزر دوبارہ کھولیں اور یہ صفحہ دوبارہ کھولیں۔ اوپر والی پٹی ہری ہو جانی چاہیے۔',
  'Firefox: **Settings** > **Privacy & Security** > **View Certificates…** > **Authorities** > **Import…** and tick **Trust this CA to identify websites**. For command-line tools (curl, the mobile app’s build tools), the system store:':
    'Firefox: **Settings** > **Privacy & Security** > **View Certificates…** > **Authorities** > **Import…** اور **Trust this CA to identify websites** پر نشان لگائیں۔ کمانڈ لائن والے ٹولز (curl، موبائل ایپ بنانے کے ٹولز) کے لیے سسٹم کی فہرست:',
}
