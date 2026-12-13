# جرد المصدر والاعتماديات

النسخة المصححة تضم 92 ملفاً بما في ذلك SHA256SUMS. الجرد الآلي يحدد المسار والحجم وSHA-256 لكل ملف والاستيرادات لكل وحدة Python في `source-inventory.json` ضمن ملف الأدلة. بيان المقارنة `source-diff.log` يحدد الفرق عن الأصل التاريخي الذي ضم 90 ملفاً.

| الطبقة وفق UIA §3 | المصدر التنفيذي | الفجوة المؤثرة في العقد |
|---|---|---|
| 1 Core Runtime, Integration & Trust | `__main__.py`، `deployment.py`، `trust.py`، `entitlement.py` | CLI وملفات تشغيل، native API وخدمة readiness مقيدة خارجة عن التنفيذ الحالي |
| 2 Data Understanding & Enterprise Context | `data.py`، `store.py`، `intelligence.py` | خرائط مدخلات ولقطات، المصالحة المتعددة المصادر وفصل تعارض عن نقص بصورة أوسع |
| 3 Rules, Policies & Governance | `authority.py`، `catalog.py`، `governance_queue.py`، `model_governance.py` | مصفوفة صلاحيات الخدمة وفصل تفعيل أنواع التغييرات عبر جميع المسارات |
| 4 Evidence, Confidence & Validation | `store.py`، `measurement.py`، `audit_integrity.py` | سجل صلاحية وثقة ونضج مستقل لكل مخرج جوهري، حيازة شاهد مستقلة |
| 5 Learning & Improvement | `operations.py`، `management.py`، `model_governance.py` | نشر وتراجع واضحان لكل نوع بإثبات قرار اعتيادي بعد التغيير |
| 6 Skills & Knowledge | `catalog.py`، `rc3/edksl/methods.py` | تسوية عقود المهارات وإصدارات المعرفة مع جهة الاعتماد |
| 7 Forecasting & Scenario | `forecast.py`، `model_governance.py` | توسيع الانحراف والحساسية والتحقق بعد رصد الواقع |
| 8 Decision Intelligence | `engine.py`، `intelligence.py`، `scheduling.py`، `portfolio.py`، `quality.py` | توحيد البدائل والقيود والتطبيع وتوثيق تكلفة الفرصة |
| 9 Explanation & Communication | أثر القرار في `store.py` و`management.py` وعقود CLI | اكتمال بيانات السبب والمخاطر والثقة من الأثر المثبت |
| 10 Enterprise Decision & Management Experience | `workflow.py`، `management.py`، `operations.py`، `orchestration.py` | مسارات متوازية للقضايا والقرار تحتاج اختيار سجل حقيقة واحد لكل كيان. الملكية التشغيلية للتطبيق تظل وفق UIA |

## اتجاه الاعتماد الفعلي

- `__main__.py` مدخل الأوامر إلى وحدات حالات الاستخدام. عقود JSON الأربعة تصف CLI والإدارة وسجل الأحداث وتصدير الأدلة.
- `store.Brain` يؤلف التخزين مع الإدخال وسجل التدقيق والسياسات والحساب، ويعتمد مباشرة على `Rc3Database` وSQLite. توجد ترحيلات SQL حتى schema 9. لا يوجد محول قاعدة آخر.
- `engine.py` يستدعي دوال إعادة الطلب وبصمة البيانات من دون استيراد SQLite مباشرة. وحدات التحليل والمحفظة والجودة تعتمد على طبقات تقرأ اللقطات، و`orchestration.py` يستورد SQLite مباشرة. يُحافظ على الحساب، وتُنقل تبعيات المعاملة والاستعلام إلى محولات بعد اعتماد العقود.
- `Management` يتصل بـ `FileOutbox` وإيصالات التنفيذ والقياس. سجل دورة القرار `DecisionWorkflow` وصندوق `WorkflowInbox` موجودان أيضاً. يلزم فحص الملكية والتوافق على مستوى الانتقالات قبل دمج المسارين.
- الاستيراد وCLI وحساب القرار ممكنة محلياً. مراجعة خدمة خارجية معتمدة، مفاتيح التشغيل، الشهود، تمارين عقدة النشر وشروط إعادة التوزيع ما زالت مفتوحة.

## التبعيات

قفل التشغيل يحدد cryptography 50.0.0 وcffi 2.1.1 وpycparser 3.0. قفل التحقق يضيف jsonschema وتبعياته. مكتبة Python القياسية تشمل sqlite3 وdecimal وurllib. يوجد ملف متطلبات قديم لمسار Overlay. القيود المباشرة وحدها لا تثبت بصمات ملفات التثبيت ولا ترخيص إعادة توزيعها لكل منصة. ملف البيئة يسجل الانحراف عن قفل التحقق. لا يوجد اعتماد تحليلي أساسي مثبت على مولد AI في مسارات الاختبار المحلية.
