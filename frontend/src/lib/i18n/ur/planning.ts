// Urdu for equipment downtime, the replacement plan, and the vendor and
// planning details on repairs and categories.
// English text -> everyday Urdu. See lib/i18n/tr.ts.
export const planning: Record<string, string> = {
  // --- equipment downtime ---
  'Equipment downtime': 'مشینیں کتنے دن بند رہیں',
  'How many days each machine was out of service, and how quickly vendors came and fixed it.':
    'ہر مشین کتنے دن کام سے باہر رہی، اور کمپنی کتنی جلدی آئی اور ٹھیک کیا۔',
  'Empty: 1 January this year.': 'خالی: اس سال یکم جنوری سے۔',
  'Empty: today.': 'خالی: آج تک۔',
  'Critical equipment only': 'صرف اہم مشینیں',
  'Categories marked as critical in Categories & fields.':
    'وہ قسمیں جنہیں "قسمیں اور خانے" میں اہم مشین لکھا گیا ہے۔',
  '{from} to {to} ({days} days)': '{from} سے {to} تک ({days} دن)',
  'Machines tracked': 'کتنی مشینیں دیکھی گئیں',
  'Days out of service': 'کام سے باہر دن',
  '{count} machine(s) had downtime': '{count} مشینیں بند رہیں',
  'Out of service now': 'ابھی بند ہیں',
  'Average availability': 'اوسطاً کتنا وقت چلیں',
  'No category is marked as critical equipment yet.': 'ابھی کسی قسم کو اہم مشین نہیں لکھا گیا۔',
  'Mark them in Categories & fields.': '"قسمیں اور خانے" میں لکھیں۔',
  'No equipment matches these filters.': 'ان شرطوں پر کوئی مشین نہیں ملی۔',
  'Machines, worst first': 'مشینیں، سب سے زیادہ بند پہلے',
  'Days down': 'بند دن',
  Availability: 'چلتی رہی',
  Now: 'ابھی',
  'Vendor(s)': 'کمپنی',
  'Down since {date}': '{date} سے بند',
  'In service': 'چل رہی ہے',
  'Show all {count}': 'سب {count} دکھائیں',
  'Vendor turnaround': 'کمپنی کتنی جلدی آئی',
  'No vendor was recorded on a repair in this period. Add the vendor and the day it was called on each repair.':
    'اس عرصے میں کسی مرمت پر کمپنی نہیں لکھی گئی۔ ہر مرمت پر کمپنی اور اسے بلانے کا دن لکھیں۔',
  Vendor: 'کمپنی',
  'Days to come (average / longest)': 'آنے میں دن (اوسط / سب سے زیادہ)',
  'Days to fix (average / longest)': 'ٹھیک کرنے میں دن (اوسط / سب سے زیادہ)',
  'Waiting for a visit': 'ابھی تک نہیں آئی',
  'Counted from the repair log: a repair runs from the day it was logged to the day it was fixed (still open: to today). Repairs of one machine that overlap are counted once.':
    'مرمت کے ریکارڈ سے گنا گیا: مرمت لکھنے کے دن سے ٹھیک ہونے کے دن تک (ابھی کھلی ہے تو آج تک)۔ ایک مشین کی ایک ساتھ چلنے والی مرمتیں ایک بار گنی جاتی ہیں۔',

  // --- replacement plan ---
  'Replacement plan': 'کیا بدلنا ہے',
  'What to replace in the budget year, most urgent first, with an estimated cost for the budget request.':
    'بجٹ کے سال میں کیا بدلنا ہے، سب سے ضروری پہلے، بجٹ کی درخواست کے لیے اندازاً قیمت کے ساتھ۔',
  'Budget year': 'بجٹ کا سال',
  'Inflation per year (%)': 'ہر سال مہنگائی (%)',
  'Raises old purchase costs to today’s prices.': 'پرانی خرید کی قیمت کو آج کی قیمت تک بڑھاتا ہے۔',
  'To replace in {year}': '{year} میں بدلنا ہے',
  'Critical equipment': 'اہم مشین',
  'Estimated total': 'اندازاً کل قیمت',
  'Need an estimate': 'قیمت کا اندازہ چاہیے',
  'Not in the total': 'کل میں شامل نہیں',
  'Nothing needs replacing on these rules.': 'ان اصولوں پر کچھ بدلنے کی ضرورت نہیں۔',
  'Set useful life and replacement cost in Categories & fields.':
    '"قسمیں اور خانے" میں کام کی عمر اور نئی قیمت لکھیں۔',
  Score: 'نمبر',
  Why: 'کیوں',
  'Age / life (years)': 'عمر / کام کی عمر (سال)',
  'Repairs, 3 years': 'مرمت، 3 سال',
  'Estimated cost': 'اندازاً قیمت',
  Critical: 'اہم',
  'Missing: {fields}': 'نہیں لکھا: {fields}',
  'Past useful life': 'کام کی عمر پوری',
  'Frequent repairs': 'بار بار مرمت',
  'Costly repairs': 'مہنگی مرمت',
  'Category estimate': 'قسم کی لکھی قیمت',
  'Purchase cost + inflation': 'خرید کی قیمت + مہنگائی',
  'Needs an estimate': 'قیمت کا اندازہ چاہیے',
  'purchase date': 'خرید کی تاریخ',
  'useful life': 'کام کی عمر',
  condition: 'حالت',
  'purchase cost': 'خرید کی قیمت',
  'useful life used': 'کام کی عمر کتنی گزری',
  'repair cost': 'مرمت کا خرچ',
  'repair frequency': 'کتنی بار مرمت',
  'critical equipment': 'اہم مشین',
  'Listed when, by the end of the budget year, an item is past its useful life, or it is in poor condition, repaired often, or its repairs in three years cost half its price or more.':
    'فہرست میں تب آتا ہے جب بجٹ کے سال کے آخر تک اس کی کام کی عمر پوری ہو جائے، یا حالت خراب ہو، بار بار مرمت ہوئی ہو، یا تین سال کی مرمت پر اس کی آدھی قیمت یا زیادہ خرچ ہوا ہو۔',
  'Score out of 100: {weights}. Missing data adds nothing.':
    '100 میں سے نمبر: {weights}۔ جو نہیں لکھا وہ کچھ نہیں جوڑتا۔',
  'Estimate: the category’s replacement cost if set; otherwise the purchase cost raised by {rate}% a year since purchase.':
    'اندازہ: قسم کی لکھی نئی قیمت؛ نہ ہو تو خرید کی قیمت، خرید سے ہر سال {rate}% بڑھا کر۔',

  // --- categories ---
  'Downtime and replacement planning': 'بند دن اور بدلنے کا منصوبہ',
  'MRI, CT, ventilators, dialysis machines… Its items are tracked in the downtime report.':
    'MRI، CT، وینٹی لیٹر، ڈائلیسز مشین… اس کی مشینوں کے بند دن رپورٹ میں آتے ہیں۔',
  'Useful life (years)': 'کام کی عمر (سال)',
  'After this many years an item is due for replacement.': 'اتنے سال بعد اسے بدلنے کا وقت ہے۔',
  'Replacement cost (PKR)': 'نئی کی قیمت (روپے)',
  'What one new unit costs today. Empty: purchase cost plus inflation.':
    'آج ایک نئی کتنے کی ہے۔ خالی: خرید کی قیمت اور مہنگائی۔',
  'Useful life {years} years': 'کام کی عمر {years} سال',

  // --- repairs: the vendor ---
  Technician: 'کام کرنے والا',
  'Who did the work: a person or a company.': 'کس نے کام کیا: کوئی شخص یا کمپنی۔',
  'Vendor company': 'کمپنی کا نام',
  'e.g. Siemens Healthineers': 'مثلاً Siemens Healthineers',
  'Called on': 'کب بلایا',
  'Came on': 'کب آئی',
  'Vendor details': 'کمپنی کی تفصیل',
  'Vendor: {name}': 'کمپنی: {name}',
  ' · called {date}': ' · {date} کو بلایا',
  ' · came {date}': ' · {date} کو آئی',
  ' · not come yet': ' · ابھی نہیں آئی',

  // --- restoring a deleted item ---
  'An administrator can restore it later, giving a reason.':
    'بعد میں ایڈمنسٹریٹر وجہ لکھ کر اسے واپس لا سکتا ہے۔',
  'Restore this item?': 'یہ سامان واپس لائیں؟',
  'It comes back exactly as it was: in the inventory, the reports and the alerts. Requests cancelled when it was deleted stay cancelled.':
    'یہ ویسا ہی واپس آئے گا جیسا تھا: سامان کی فہرست، رپورٹوں اور الرٹ میں۔ ہٹاتے وقت منسوخ ہونے والی درخواستیں منسوخ ہی رہیں گی۔',
  'e.g. Deleted by mistake': 'مثلاً غلطی سے ہٹایا گیا',
  'Restoring…': 'واپس لایا جا رہا ہے…',
  'Restore item': 'سامان واپس لائیں',
}
