# CreaCrafKit PrintGuard

**فحص محلي لملفات PDF قبل الطباعة والنشر** — اكتشف مشاكل مقاس القص (trim)،
وهامش القص (bleed)، وتضمين الخطوط، ودقة الصور *قبل* رفع كتابك إلى مزوّد طباعة.

يعمل PrintGuard بالكامل على جهازك. ملفاتك لا تُرفع إلى أي مكان، ولا تحتاج
حسابا أو مفتاح API.

يفحص البرنامج أيضاً التصريحات عن السكربتات والمرفقات والإجراءات الخارجية
والنماذج التفاعلية داخل PDF، ويبلّغ عن تصريح PDF/X إن وجد. لا ينفذ هذه
الإجراءات ولا يستخرج المرفقات، ولا يُعد بديلاً عن برنامج الحماية أو أداة
التحقق المعياري الكامل.

> ⚠️ PrintGuard أداة فحص عامة. لا ينتمي إلى Amazon KDP أو أي مزوّد طباعة،
> ونجاح التقرير لا يضمن قبول المزوّد لملفك. تحقق دائما من مواصفات مزوّدك الحالية.

## ماذا يفحص؟

- **بنية الملف** — ملفات غير PDF، ملفات تالفة/مقطوعة، ملفات فارغة، وملفات
  PDF مشفرة بكلمة سر.
- **الصفحات** — عدد الصفحات؛ مقاس كل صفحة بالنقاط والبوصة والمليمتر؛ اختلاف
  المقاسات؛ والمطابقة مع مقاس قص مستهدف ضمن تسامح قابل للضبط.
- **صناديق الصفحة** — Media/Crop/Trim/Bleed/Art؛ غياب `BleedBox` وعدم كفاية
  هامش الـ bleed خارج صندوق القص.
- **الخطوط** — الخطوط المعلنة في موارد الصفحة، وهل كل خط مضمّن، ودرجة يقين
  الحكم (`confirmed` أو `heuristic` أو غير معروف — دون تخمين).
- **الصور** — الأبعاد البكسلية وDPI الفعّال المحسوب من موضع الصورة الفعلي؛
  وعند تعذّر الحساب يُبلَّغ عن DPI كـ `null` لا كرقم مختلق.
- **العربية واتجاه RTL** — كشف النص العربي القابل للاستخراج، وتنبيه عند
  وجود أشكال العرض التقديمية (presentation forms) التي تكسر البحث وإعادة
  التشكيل، وفحص تضمين خطوط الصفحات العربية، وخيار `--rtl` لعكس جهة هامش
  التجليد (gutter). تنبيه مهم (تم التحقق 2027-01-01 من مساعدة KDP الرسمية):
  **العربية على KDP للكتب الإلكترونية فقط — نشر كتاب ورقي بالعربية غير متاح
  حاليا**؛ الطباعة الورقية باتجاه RTL مدعومة فقط بالعبرية واليديشية واليابانية.
- **المعالجة الدفعية** — فحص ملفات كثيرة أو مجلد كامل دفعة واحدة.
- **التقارير** — نص مقروء، JSON للآلة، وHTML مستقل.
- **أكواد خروج للـ CI** — `0` نجاح، `1` أخطاء فحص، `2` خطأ استعمال/إدخال.

## التثبيت

يتطلب Python 3.9+. التبعية الوحيدة وقت التشغيل هي
[pypdf](https://pypi.org/project/pypdf/) (Python خالص، ترخيص BSD-3-Clause).

```bash
git clone https://github.com/Sarrakaramostefa/creacrafkit-printguard.git
cd creacrafkit-printguard
pip install .
```

## البدء السريع

```bash
# توليد ملف PDF عينة أصلي وفحصه
python examples/make_sample_pdf.py sample.pdf
printguard check --profile coloring-book sample.pdf

# فحص ملفاتك
printguard check --profile interior-bw my-book-interior.pdf
printguard check --profile cover --trim 17.5x11.25 my-cover.pdf

# فحص مجلد كامل مع تقرير JSON للأتمتة
printguard check --profile interior-bw --recursive --format json ./books/

# تقرير HTML للمشاركة مع متعاون
printguard check --profile coloring-book --format html -o report.html book.pdf
```

## إصلاح الصناديق والبيانات الوصفية (v0.9.0)

يكتب `printguard fix` **نسخة جديدة** مع إصلاحات حتمية لصناديق
TrimBox/BleedBox/CropBox وللبيانات الوصفية (metadata). ملف الإدخال لا
يُكتب فوقه أبدا — يُرفض نفس المسار (بما فيه الروابط الرمزية والصلبة) حتى
مع `--force`، والملف الموجود مسبقا يحتاج `--force`.

```bash
# داخل كتاب KDP بمقاس الـ bleed لكن دون TrimBox/BleedBox
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11

# معاينة كل التغييرات المخططة دون كتابة أي ملف
printguard fix book.pdf --dry-run --profile kdp-paperback --trim 8.5x11 --format json

# حذف البيانات الوصفية قبل الرفع (KDP يطلب ملفا دون metadata)
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11 --strip-metadata
```

الهندسة تتبع البروفايل: داخل الكتاب بثلاث حواف bleed (KDP وIngramSpark)
يحصل على trim ملتصق بحافة التجليد (gutter) وbleed في الخارج والأعلى
والأسفل (ينعكس مع `--rtl`)؛ الأغلفة bleed من كل الجهات؛ والبروفايلات
العامة trim في الوسط. يُقصّ BleedBox عند MediaBox — الصناديق لا تخلق
محتوى bleed غير موجود في الصفحة. محتوى الصفحات والخطوط والصور تُنسخ دون
تغيير مقصود، لكن pypdf يعيد كتابة بنية الملف — عاين النسخة المصلحة قبل
النشر. الملف المشفر ينتج نسخة غير مشفرة مع تحذير. كود الخروج `1` يعني
أن النسخة كُتبت لكن أخطاء إعادة الفحص باقية، و`2` يعني رفضا دون أي مخرجات.

## البروفايلات

| البروفايل | مقاس القص | Bleed | أدنى DPI للصور | ملاحظات |
|---|---|---|---|---|
| `generic` | — | — | 150 | دون مقاس ثابت؛ بنية وخطوط واختلاف مقاسات |
| `interior-bw` | 6 × 9 بوصة | 0 | 300 | داخل كتاب أبيض وأسود شائع |
| `coloring-book` | 8.5 × 11 بوصة | 0.125 بوصة | 300 | داخل كتاب تلوين/أنشطة |
| `cover` | يُضبط بـ `--trim` | 0.125 بوصة (مطلوب) | 300 | عرض الغلاف يعتمد على الكعب |
| `kdp-paperback-rtl` | يُضبط بـ `--trim` | 0.125 بوصة | 300 | ورقي KDP باتجاه RTL (عبري/يديشي/ياباني فقط، ليس عربيا) |
| `kdp-hardcover` | يُضبط بـ `--trim` | 0.125 بوصة | 300 | داخل غلاف صلب KDP: 75–550 صفحة |
| `kdp-hardcover-cover` | — | wrap | 300 | مجموعة جزئية موثقة فقط؛ المقاس الدقيق/الكعب غير موثق |
| `ingramspark` | يُضبط بـ `--trim` | 0.125 بوصة | 300 | داخل IngramSpark: 18 صفحة على الأقل، هوامش موصى بها 0.5 بوصة، CMYK |
| `ingramspark-cover` | — | 0.125 بوصة | 300 | غلاف IngramSpark: نص الكعب من 48 صفحة؛ المقاس الدقيق غير موثق |

هذه إعدادات عامة بمقاسات شائعة، ليست مواصفة رسمية لأي مزوّد. استخدم بروفايلا
JSON مخصصا لمتطلباتك الدقيقة (انظر `examples/custom-profile.json` و
[`docs/profiles.md`](docs/profiles.md)):

```bash
printguard check --profile examples/custom-profile.json book.pdf
printguard profiles   # قائمة البروفايلات المدمجة
```

ملف PDF مشفر؟ مرّر كلمة السر عبر متغير بيئة (لا كوسيط سطر أوامر أبدا):
`PRINTGUARD_PDF_PASSWORD=... printguard check book.pdf`

## التوثيق

- [الاستعمال](docs/usage.md) — الأوامر والخيارات وأكواد الخروج ووصفات CI
- [مرجع الفحوص](docs/checks.md) — كل رمز مشكلة ودرجة خطورته
- [البروفايلات](docs/profiles.md) — المدمجة ومخطط JSON المخصص
- [الحدود](docs/limitations.md) — ما لا يستطيع PrintGuard تحديده بصدق

## التطوير

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
```

ملفات PDF للاختبار تُولَّد برمجيا — المستودع لا يحتوي ملفات ثنائية ولا كتبا
لأطراف ثالثة. انظر [CONTRIBUTING.md](CONTRIBUTING.md).

## الترخيص

[MIT](LICENSE) © CreaCrafKit. التبعية الوحيدة وقت التشغيل، pypdf، بترخيص
BSD-3-Clause.
