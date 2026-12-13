# Feature Atlas booking walkthrough

[English animation](feature-atlas-en.gif) · [العرض بالعربية](feature-atlas-ar.gif) · [Setup](../../feature-atlas/README.md)

The 18-second animation shows selected fields from two local CLI responses. The layout and timing are illustrative. The file paths, symbols, feature IDs and test recommendations come from the [booking example](../../examples/booking/). The example sends no notifications.

From a trusted checkout after installation, run the following in a POSIX shell.

```sh
ATLAS="$(pwd -P)/feature-atlas/bin/feature-atlas"
cd examples/booking
"$ATLAS" trace --root . --scope src --feature confirm-booking --bindings feature-atlas-symbols.json
"$ATLAS" impact --root . --scope src --file src/notices.py
```

| Time | Observation |
| --- | --- |
| 0–6.5 s | `confirm_booking()` in `src/booking.py` calls `send_notice()` defined in `src/notices.py`. |
| 6.5–13 s | `notice-delivery` names the file. `confirm-booking` calls into it. The map links the planned `reminder-plan` to booking. |
| 13–18 s | The tool recommends regression tests for booking and notice delivery. The report says `executed: false`. |

## بالعربية

يعرض الفيديو حقولاً مختارة من نتائج الأمرين أعلاه. يمكنك تكرار التجربة بعد [تثبيت المحرّك](../../feature-atlas/references/usage-ar.md). عند تغيير ملف الإشعارات يقترح المحرّك اختبار تأكيد الحجز وإرسال الإشعار. يبقى التذكير مقترحاً في الخريطة. لم تُنفَّذ اختبارات التطبيق أثناء التحليل.
