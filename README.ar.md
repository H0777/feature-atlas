<div dir="rtl" lang="ar">

# Feature Atlas

تتبّع الميزة من قرار موثّق في Markdown إلى الكود الذي ينفّذها. أو ابدأ من ملف تغيّر لتعرف أي ميزات تحتاج إلى مراجعة ولماذا.

[English](README.md) · [جرّب الخريطة](#جرّب-الخارطة-وحدها) · [إعداد تحليل الكود](feature-atlas/references/usage-ar.md) · [ملف المهارة](skills/feature-atlas/SKILL.md) · [توافق الخرائط في 0.10.1](skills/feature-atlas/references/usage-ar.md#تحديث-الخريطة-ضمن-المهمة) · [الإصدارات](https://github.com/H0777/feature-atlas/releases)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/brand/trace-f-cover.svg">
  <source media="(max-width: 640px)" srcset="docs/brand/trace-f-cover-compact.svg">
  <img src="docs/demo/feature-atlas-ar.gif" alt="يتتبّع Feature Atlas إرسال الإشعار عند تأكيد حجز ثم يعرض الميزات المتأثرة ويقترح اختبارات لها.">
</picture>

**[شاهد العرض بالعربية خلال 18 ثانية](https://github.com/H0777/feature-atlas/releases/download/v0.3.1/feature-atlas-ar.mp4)** · [جرّبه بنفسك](docs/demo/README.md) · [ترخيص MIT](LICENSE)

**إذا غيّرنا `src/notices.py`، شنو نراجع؟** في مثال الحجز تظهر ثلاث ميزات، وكل وحدة لسبب مختلف:

- **ابدأ بإرسال الإشعار (`notice-delivery`).** [سجلّ الميزة](examples/booking/FEATURES.md) يذكر الملف المتغيّر بالاسم.
- **بعدها راجع تأكيد الحجز (`confirm-booking`).** دالة [<code dir="ltr">confirm_booking()</code>](examples/booking/src/booking.py#L3-L4) تستدعي <code dir="ltr">send_notice()</code> الموجودة في هذا الملف.
- **خلِّ التذكير (`reminder-plan`) منفصل.** ارتباطه بالحجز موجود في خارطة المنتج فقط. هو ضمن الخطة، مو دالة ثانية تستدعي الإشعار.

## كيف تساعد Feature Atlas على تقليل هلوسة نماذج الذكاء الاصطناعي؟

اسأل المساعد «هل يصل إشعار للمستخدم عند تأكيد الحجز؟». قد يوحي اسم الدالة بأن الإرسال تمّ. عند تتبّع التنفيذ، تصبح الإجابة أدق.

> وجدت استدعاء `send_notice()` في [السطر الرابع من booking.py](examples/booking/src/booking.py#L4). [تنفيذ الدالة](examples/booking/src/notices.py#L1-L2) يعيد `True` فقط. لا أملك دليلًا على وصول إشعار إلى المستلم. التذكير ما زال مخططًا، ولم يُرفق تقرير اختبار لهذه النسخة.

توجّه [تعليمات المهارة](skills/feature-atlas/SKILL.md) المساعد إلى ذكر مصدر كل ادعاء ونطاق الفحص، وشرح ما استنتجه وما بقي مجهولًا. جرّب حذف الاستدعاء من نسخة تجريبية وإعادة التحليل. هكذا يمكن كشف التعارض بين الخريطة القديمة والكود الحالي.

[اقرأ أمثلة التحقق بالعربية](feature-atlas/references/usage-ar.md#تقليل-هلوسة-النماذج). استخدم [فحص الادعاءات والمقارنة بين الإجابات](feature-atlas/references/usage-ar.md#التحقق-من-الادعاءات) لقياس الدقة والامتناع عن الجزم عند نقص الأدلة بصورة مستقلة عن دقة تحليل العلاقات.

## جرّب الخارطة وحدها

تحفظ خريطة **Feature Atlas** قرارات المنتج والروابط بين الميزات وتاريخ تعديلها في ملف Markdown واحد. جرّبها باستخدام Python 3.9 أو أحدث دون تثبيت حزم إضافية.

<div dir="ltr">

```sh
git clone https://github.com/H0777/feature-atlas.git
cd feature-atlas
python3 examples/demo.py
```

</div>

في قسم `incoming` راح تشوف `visit-reminder` تحت <code dir="ltr">@BOOKING</code> وتحت <code dir="ltr">@NOTICES</code>: سواء بدأت من الحجز أو الإشعارات، تلقى التذكير المخطّط له. يطبع المثال الخارطة مع الرسم وسجل التعديلات من مشروع مؤقت، وما يغيّر ملفات مشروعك. تقدر بعدها [تستخدم الخارطة في مشروعك](#استخدم-الخارطة-في-مشروعك)، أو تشغّل اختبارات الخارطة نفسها بالأمر <code dir="ltr">python3 scripts/test_map.py</code>.

## تثبيت المهارة لمساعد البرمجة

تساعد [مهارة Feature Atlas](skills/feature-atlas/SKILL.md) مساعد البرمجة على تتبّع الميزة وتقدير أثر التغييرات واقتراح الاختبارات. احتفظ بالمستودع كاملاً في مجلد موثوق خارج التطبيق الذي تريد فحصه. يحتاج المثبّت إلى محرّك الخريطة ومثال الحجز أيضاً.

[تحقّق من الحزمة وإثبات منشئها الموقّع](feature-atlas/references/usage-ar.md) قبل فكّها أو تشغيل المثبّت. على macOS أو Linux مع glibc، استخدم CPython 3.14 بمعمارية 64 بت مع تفعيل GIL. نفّذ الأوامر التالية من جذر المستودع.

<div dir="ltr">

```sh
python3.14 -IB feature-atlas/run.py install --check
python3.14 -IB feature-atlas/run.py install
python3.14 -IB feature-atlas/run.py doctor
```

</div>

**على Windows x64** يعمل المحرّك مباشرة من PowerShell دون WSL. استخدم حزمة Windows ZIP ونسخة CPython القياسية بمعمارية x64 من سلسلة 3.12 ابتداءً من 3.12.6 أو سلسلة 3.13 أو 3.14. نفّذ من جذر الحزمة بعد فكّها

<div dir="ltr">

```powershell
py -3 -IB .\feature-atlas\run.py install
py -3 -IB .\feature-atlas\run.py doctor
py -3 -IB .\feature-atlas\run.py trace --root .\examples\booking --scope src --analyzer auto --feature confirm-booking
```

</div>

أضف `--register` لأمر التثبيت على Windows إذا أردت نسخ المهارة إلى `%USERPROFILE%\.agents\skills\feature-atlas`. لا يتغيّر PATH. يبقى WSL 2 اختياريًا عبر `--distro Ubuntu` قبل الأمر.

حدّد للمساعد المسار المطلق للمشغّل في مجلد الأداة الموثوق. على Linux وmacOS أضف `--register` لأمر التثبيت فقط إذا أردت روابط دائمة للأمر والمهارة. راجع [صلاحيات المشروع والروابط والتنظيف](docs/safe-setup.md#الاستخدام-مع-مشروع) و[متطلبات العزل والتشغيل على Windows](feature-atlas/references/usage-ar.md).

**هل المحرّك مثبّت لديك؟** إذا أردت إضافة التعليمات فقط، يمكنك استخدام [أداة Skills](https://github.com/vercel-labs/skills) بدلاً من خيار `--register`. حدّد للمساعد المسار الكامل للمشغّل الموثوق.

<div dir="ltr">

```sh
npx skills add H0777/feature-atlas --skill feature-atlas
```

</div>

جرّب أن تسأل المساعد «إذا عدّلت ملف `src/notices.py` في مثال الحجز، ما الميزات التي أحتاج إلى إعادة اختبارها؟ افصل الروابط المباشرة عن استدعاءات الكود والميزات المخطط لها».

يضيف [الإصدار 0.8.0](docs/validation-0.8.0.md) تدقيق المسودات بالعربية والإنجليزية وربط العبارات بأدلة قابلة لإعادة الفحص. جرّب [التدقيق الاختياري](feature-atlas/references/usage-ar.md#تدقيق-الإجابات-في-0101) عبر `audit --suggest --ui-language ar`.

اختبرنا **الإصدار السابق 0.5.0** على macOS وLinux بمعماريتَي ARM64 وx86_64، وعلى Windows Server 2025 مع Ubuntu عبر WSL 2. راجع [تفاصيل اختبارات الأنظمة والمساعدين](docs/validation-0.5.0.md).

## تتبّع الميزة إلى الكود، أو ابدأ من الملف

بعد الإعداد، شغّل هذه الأوامر من جذر المستودع في طرفية macOS أو Linux أو WSL.

<div dir="ltr">

```sh
ATLAS=./feature-atlas/bin/feature-atlas
DEMO=examples/booking

"$ATLAS" trace --root "$DEMO" --feature confirm-booking --scope src --analyzer auto \
  --bindings feature-atlas-symbols.json
"$ATLAS" impact --root "$DEMO" --file src/notices.py --scope src --analyzer auto
```

</div>

يحصر <code dir="ltr">--scope src</code> فحص الكود بمجلد `src` داخل مثال الحجز. تقرأ الأداة هذه الملفات من دون ما تشغّلها.

- يأخذ `trace` معرّف الميزة `confirm-booking` ويتبع سجلّها إلى `src/booking.py`. يحدّد [ملف الربط](examples/booking/feature-atlas-symbols.json) الدالة <code dir="ltr">confirm_booking()</code> في السطر 3. من دون هذا الربط، يدلّك السجل على الملف، مو على دالة بعينها.
- يبدأ `impact` من الملف المتغيّر. في [هذه الحقول الأربعة من ناتج الأمر](docs/booking-impact.json)، يظهر إرسال الإشعار في `direct_features` لأن سجلّه يذكر الملف، وتأكيد الحجز في `one_hop_features` بسبب الاستدعاء، والتذكير في `product_dependents` لأنه مرتبط بالحجز في الخطة فقط. قيمة `acceptance_proven` هي `false`: [دالة الإشعار في المثال](examples/booking/src/notices.py) ترجع `True` وما ترسل أي إشعار.

### اقرأ التقرير محلياً

يطبع `trace` و`impact` النتيجة بصيغة JSON على المخرج القياسي (`stdout`). الخيار <code dir="ltr">--format html</code> يطبع صفحة HTML بلا سكربتات على المخرج نفسه، ولا ينشئ ملفاً تلقائياً. لعرض **أثر ملف الإشعار**، شغّل هذا الأمر في نفس نافذة الطرفية:

<div dir="ltr">

```sh
"$ATLAS" impact --root "$DEMO" --file src/notices.py --scope src --analyzer auto --format html
```

</div>

أضف <code dir="ltr">&gt; impact.html</code> فقط إذا تقصد إنشاء الملف أو استبدال محتواه. الصورة أدناه لتقرير **تتبّع ميزة تأكيد الحجز**، مو لتقرير أثر الملف. حتى تشوف نفس التقرير، أضف <code dir="ltr">--format html</code> إلى أمر `trace` أعلاه.

![تقرير تتبّع تأكيد الحجز: الملف src/booking.py، ورابط إلى إرسال الإشعار، ورابط وارد من التذكير المخطّط له](docs/report-preview.png)

### التصميم والمراجعة في Feature Atlas

يعرض `feature-atlas design catalog` مراحل التصميم الاختيارية. يشرح [مثال الحجز](feature-atlas/references/usage-ar.md) كيف تفصل المراجعة المستقلة عن مراجعة المتطلبات الأصلية وتتحقق من العلاقات المتوقعة في الكود. تبقى الأوامر السابقة مستقلة عن هذا المسار.

### إضافات اللغات في Feature Atlas 0.4.0

جرّب `"$ATLAS" trace --root "$DEMO" --scope src --feature confirm-booking --analyzer auto`. تختار الأداة المحلّل بحسب امتداد الملف، وتجمع علاقات تسع لغات في خريطة واحدة. يشرح [دليل الإضافات](feature-atlas/references/plugins.md) حدود كل لغة وخطوات إضافة لغة جديدة.

### الجديد في Feature Atlas 0.3.2

صار بإمكانك التحقق من مصدر الحزمة قبل تثبيتها. تحذف عملية مستقلة نسخ المصدر المؤقتة إذا توقفت الفهرسة فجأة. بعد انقطاع الكهرباء، استخدم `feature-atlas cleanup` لتنظيف البقايا دون فتح المشاريع.

افحص التثبيت بالأمر `"$ATLAS" doctor`. جرّب `"$ATLAS" health --root "$DEMO" --scope src --analyzer auto --bindings feature-atlas-targets.json` لفحص ميزة لها أكثر من دالة. يشرح [الدليل العربي](feature-atlas/references/usage-ar.md) فحص الروابط القديمة، ومعاينة إصلاح المسارات، وتحليل الأثر حتى خمس خطوات، وخطة الاختبارات، ومقارنة حالتين، وخيار محلّل Dart المحلي.

### أسئلة ثانية وقت المراجعة

- **شنو تغيّر في هذا الفرع؟** يقارن <code dir="ltr">impact --diff BASE..HEAD</code> بين نسختين محفوظتين محلياً في Git، ويبحث عن أثر الملفات المتغيّرة في رسم الكود **الحالي**. حدّد جذر مستودع Git ونطاق مصدر يطابق `HEAD`. الرسم ما يسترجع استدعاءات ملف محذوف من نسخة أقدم.
- **عندي تقرير اختبارات، شلون أستخدمه؟** يستورد <code dir="ltr">--test-results</code> تقريراً يطابق نسخة المشروع ونطاق الفحص. حتى لو كانت النتيجة `passed`، فهذا ما ورد في التقرير؛ Atlas ما شغّل الاختبار ولا تحقّق منه.
- **ما عندي خارطة بعد.** يقدر `index` يفهرس ملفات الكود اللي تحدّدها من دون خارطة. أمّا `search` و`trace` من دون <code dir="ltr">--scope</code> فيقرآن الخارطة فقط.

اختَر ملفات أو مجلدات المصدر المسموح لك بفحصها فقط. إذا ما ظهر استدعاء، فهذا ما ينفي احتمال التأثّر. يستفيد المحرك من التحليل السابق للملفات المؤهلة ويعيد ربط النطاق بعد التعديل. يختبر [مسار التحقق](.github/workflows/validation.yml) المحرّك على Windows مباشرة بثلاثة إصدارات من Python وفي أربع بيئات Linux وmacOS ويفحص جسر WSL 2 الاختياري. في [دليل Atlas](feature-atlas/references/usage-ar.md) تفاصيل حدود الفحص وربط الميزة بدالة محدّدة ورسوم Mermaid.

## عدّل الخارطة على مخطط

خارطة الميزات كلها في صفحة واحدة: ترتّبها وتعدّلها على المخطط، ثم تحفظ التعديلات بعد مراجعتها. الأمران `editor` و`apply-changes` جديدان في إصدار 0.10.0.

![محرر المخطط: الميزات وروابطها، وملفات الكود، ولوحة تعديل الميزة المختارة](docs/editor-preview-ar.jpg)

### 1. أنشئ الصفحة

```sh
"$ATLAS" editor --root "$DEMO" --scope src --analyzer auto --ui-language ar > map-editor.html
```

افتح `map-editor.html` في المتصفح. الصفحة تعمل دون إنترنت ولا تستطيع الكتابة في المشروع، ولا تحمل رمز كتابة. `--scope` اختياري ويضيف ملفات الكود وعلاقاتها للقراءة فقط.

### 2. عدّل على المخطط

| تريد | افعل |
|---|---|
| ترتيب المربعات | اسحبها، أو اضغط «ترتيب تلقائي» |
| تعديل العنوان أو الحالة أو ملف المصدر | اختر المربع ثم عدّل في اللوحة الجانبية |
| إضافة ميزة | «+ ميزة» أو نقرتان على مساحة فارغة |
| إضافة رابط | اسحب النقطة البنفسجية إلى مربع آخر |
| إزالة رابط | اختر الخط ثم «إزالة الرابط» |
| التراجع | «تراجع» و«إعادة» |

### 3. راجع ونزّل

اضغط «مراجعة وحفظ». تعرض الصفحة كل تغيير، وتنبّهك إلى ما سترفضه الخارطة، ثم تنزّل ملف التغييرات.

### 4. عاين ثم احفظ

```sh
"$ATLAS" apply-changes --root "$DEMO" --input - < ~/Downloads/atlas-demo-map-changes.json
```

هذه معاينة لا تكتب شيئًا. للحفظ خذ `token` من أمر `read` ثم كرّر الأمر بالملف نفسه:

```sh
"$ATLAS" read --root "$DEMO"
"$ATLAS" apply-changes --root "$DEMO" --writer-approved --expect "$TOKEN" --input - < ~/Downloads/atlas-demo-map-changes.json
```

- تُحفظ التغييرات دفعة كاملة أو لا يُحفظ منها شيء، ويُضاف لكل سجل متغيّر رقم مراجعة في التاريخ.
- إذا عدّل غيرك سجلًا بعد فتح الصفحة يُرفض الحفظ بدل أن يُكتب فوقه.
- مسار مصدر جديد يحتاج `--scope` يضم ذلك الملف.
- أماكن المربعات تُحفظ في `feature-atlas-layout.json` خارج تاريخ الخارطة.
- على Windows PowerShell انسخ ملف التغييرات إلى المشروع ومرّر اسمه `--input atlas-demo-map-changes.json`. تمريره عبر الأنبوب قد يُتلف النص العربي.

**حدود هذه النسخة:** لا يمكن حذف ميزة محفوظة أو تغيير معرّفها، ولا بد لكل ميزة من رابط واحد على الأقل. [التفاصيل](feature-atlas/references/usage-ar.md#محرر-المخطط).

## استخدم الخارطة في مشروعك

تدعم Feature Atlas خرائط `living-feature-map` القديمة في مكانها. احتفظ بمعرّف المشروع والمسار والسجل والعلامات. اتبع [دليل التحديث ضمن المهمة](skills/feature-atlas/references/usage-ar.md#تحديث-الخريطة-ضمن-المهمة) لتحديد الكاتب وتفعيل التحديث الاختياري. تستخدم الأمثلة المستقلة أدناه رموز كتابة خاصة بها.

من جذر مستودع الأدوات، احفظ مسار برنامج الخارطة قبل ما تنتقل إلى مشروعك:

<div dir="ltr">

```sh
MAP_TOOL="$(pwd -P)/scripts/map.py"
```

</div>

بنفس نافذة الطرفية، انتقل إلى **جذر المشروع الذي يملك الخارطة**. اختَر معرّفاً ثابتاً للمشروع ومساراً واحداً للخارطة. مثلاً، إذا كان المعرّف `demo` والمسار `docs/feature-map.md`:

<div dir="ltr">

```sh
python3 "$MAP_TOOL" read --project demo --map docs/feature-map.md
```

</div>

الأمر `read` ما ينشئ ملفاً. إذا كانت الخارطة مهيّأة، يفحصها `check` ويعرض رقم المراجعة وسجلات الميزات والروابط الواردة (`incoming`). شوف أيضاً [دليل بدء خارطة مشروع](references/start-ar.md).

<details>
<summary>للمخوّل بالكتابة فقط: تهيئة الخارطة وتسجيل قرار</summary>

أنشئ المجلد الذي سيحتوي الخارطة أولاً إذا ما كان موجوداً. راجع ناتج `read` واضبط `TOKEN` على قيمة `token` نفسها، مو على رقم المراجعة. في أداة الخارطة وحدها، اضبط `TOKEN=missing` **فقط إذا أظهر `read` أن الملف غير موجود**. إذا عندك ملف Markdown موجود، يضيف `init` القسم الخاص بالخارطة ويحافظ على النص والرسوم الأصلية عند استعمال رمز النسخة التي قرأتها.

<div dir="ltr">

```sh
python3 "$MAP_TOOL" init --project demo --map docs/feature-map.md --expect "$TOKEN"
python3 "$MAP_TOOL" read --project demo --map docs/feature-map.md
```

</div>

خذ قيمة `token` من القراءة الجديدة وحدّث `TOKEN` قبل الكتابة التالية. المثال يسجّل ملاحظات إصدار مخطّطاً لها تخص المشروع كله (<code dir="ltr">@project</code>). إذا كان القرار يخص ميزة بعينها، اربطه بمعرّف ميزة موجودة أو بعقدة معرّفة في الرسم الأصلي.

<div dir="ltr">

```sh
python3 "$MAP_TOOL" apply --project demo --map docs/feature-map.md --expect "$TOKEN" <<'JSON'
{"id":"release-notes","title":"ملاحظات إصدار المشروع","links":["@project"],"status":"planned"}
JSON
python3 "$MAP_TOOL" check --project demo --map docs/feature-map.md
```

</div>

يستبدل `apply` سجلّ الميزة كاملاً، فاحتفظ بالروابط التي تريد بقاءها. إذا كان السجل مطابقاً، ما تضاف مراجعة جديدة. حالة `source` تتطلّب مسار `source` نسبياً لملف موجود. هذا يسجّل الملف الذي فحصته، مو إثبات أن الميزة تعمل. لا تسجّل أسراراً أو بيانات شخصية لأن القيم القديمة تبقى في التاريخ.

</details>

يستخدم Atlas صيغة Markdown نفسها، لكن **رموز الكتابة مختلفة**. تحتاج أوامر `init` و`apply` و`sync` إلى <code dir="ltr">--writer-approved --expect TOKEN</code> مع رمز حديث من `read` في Atlas لنفس نسخة المشروع ومعرّفه ومسار الخارطة. لا تمرّر رمز أداة الخارطة ولا `missing`، حتى لو الخارطة جديدة.

احفظ الخارطة في Git مع التغيير الذي تصفه. خلّوا شخصاً واحداً مسؤولاً عن الكتابة، واقرؤوا الخارطة من جديد إذا صار تعارض. القفل ينسّق الكتابة على نظام ملفات واحد، مو بين جهازين. إذا اختلفت نسختان، احتفظوا بالاثنتين وقارنوا السجلات قبل إعادة تطبيق التغيير. لا تمسحوا قفل كاتب آخر ولا تعدّلوا التاريخ الذي ولّدته الأداة.

الأدوات ما تراقب الملفات بالخلفية، وما ترفع تغييرات أو تنشر تطبيقات. الأمثلة تجريبية. تخضع ملفات المشروع الأصلية [لترخيص MIT](LICENSE)، وتحتفظ التبعيات الخارجية بتراخيصها الخاصة.

[ملفات شعار Feature Atlas](docs/brand/)

</div>
