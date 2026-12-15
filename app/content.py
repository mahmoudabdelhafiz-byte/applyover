"""Public marketing content (English + Arabic): landing copy, FAQ, guides.
Edit freely. Guides are listed in the sitemap automatically. Keep claims accurate — no promised outcomes."""
from __future__ import annotations

LANDING = {
    "en": {
        "title": "ApplyOver: AI Job Applications & Cover Letters (Free)",
        "description": ("Upload your CV once. ApplyOver finds matching jobs in the Gulf, Egypt and remote, writes tailored "
                        "cover letters and applies for jobs you approve. Free."),
        "h1": "Manual applying is over.",
        "lead": ("Upload your CV once. ApplyOver finds jobs that really match you, explains why, writes a tailored cover letter "
                 "and applies for the jobs you approve — on company career sites, by email and on LinkedIn."),
        "cta": "Create a free account", "cta2": "How it works", "signin": "Sign in", "pricing": "Pricing", "guides": "Guides",
        "mock_title": "Today's matches",
        "how_h": "How ApplyOver works",
        "how": [("Upload your CV", "AI reads your skills and experience and suggests the roles to target. You can edit everything."),
                ("Review your matches", "Every morning you get scored jobs with the reasons they fit, your skill gaps and a ready cover letter."),
                ("Approve — it applies", "The free ApplyOver browser extension fills and submits the forms. Nothing is sent without your approval.")],
        "feat_h": "Everything you need to get hired faster",
        "features": [("AI job matching", "Jobs from many sources, scored against your CV — not just keywords."),
                     ("AI cover letters", "A tailored letter for every job, based only on your real experience."),
                     ("Auto-apply extension", "Fills application forms and uploads your CV on Greenhouse, Lever, Workable, Ashby and more."),
                     ("Free CV check", "A 0–100 score with fixes recruiters and ATS filters care about."),
                     ("Skill gap analysis", "See which skills employers ask for most — and free courses to learn them."),
                     ("Interview prep (Pro)", "Likely questions for each job, with tips based on your own CV.")],
        "region_h": "Built for job seekers in the Gulf and Egypt",
        "region": ("Search jobs in Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain, Oman and Egypt — or remote roles worldwide. "
                   "Save any job from LinkedIn, Bayt or GulfTalent with one click and get a cover letter for it."),
        "trust_h": "Honest and safe by design",
        "trust": [("Never invents experience", "Letters and answers use only what is in your CV."),
                  ("Your data is protected", "CVs are encrypted. Download or delete everything any time."),
                  ("You stay in control", "Daily limits, and on LinkedIn you always press the final Submit.")],
        "talent_h": "Open to IT projects?",
        "talent": ("ApplyOver is a free service by Barmageyat. You can also choose to join the Barmageyat talent pool and be "
                   "considered for paid IT and outsourcing projects — optional, and you can leave any time."),
        "faq_h": "Frequently asked questions",
        "final_h": "Stop filling forms. Start getting interviews.", "final_cta": "Start free",
        "footer": "ApplyOver is a free service by Barmageyat",
        "note": "Free plan, no card needed.",
        "demo": {
            "label": "Animated demo: ApplyOver reads a CV, finds matching jobs, writes a cover letter and submits an application",
            "pause": "Pause the demo", "play": "Play the demo",
            "steps": ["Reads your CV", "Finds matching jobs", "Writes your letter", "Applies when you approve"],
            "cv_title": "Senior IT Engineer", "cv_sub": "10 years in IT, Riyadh",
            "chips": ["Azure", "SQL Server", "C#", "ITIL", "Team leadership", "Networking"],
            "tickets": [("92", "IT Operations Manager", "Riyadh, via Greenhouse", "Matches Azure, ITIL and team leadership"),
                        ("86", "Cloud Infrastructure Lead", "Remote, via Lever", "Matches Azure and networking"),
                        ("71", "Solutions Architect", "Dubai, via Workable", "Missing: Kubernetes")],
            "to": "To: Hiring team, IT Operations Manager",
            "letter": ("Dear Hiring Team,\n\nOver the last ten years I've run IT operations for 24/7 sites — most recently "
                       "moving 120 servers to Azure with no downtime. Your role asks for exactly that mix of cloud, ITIL "
                       "and team leadership…"),
            "facts": "Written only from facts in your CV",
            "fields": [("Full name", "✓ filled"), ("Email", "✓ filled"), ("CV", "✓ CV.pdf"), ("Cover letter", "✓ attached")],
            "send": "Submit application", "stamp": "Applied",
        },
        "places_h": "Built for job seekers in the Gulf and Egypt",
        "places": ["Saudi Arabia", "UAE", "Qatar", "Kuwait", "Bahrain", "Oman", "Egypt", "Remote"],
    },
    "ar": {
        "title": "ApplyOver | التقديم على الوظائف بالذكاء الاصطناعي مجاناً",
        "description": ("ارفع سيرتك مرة واحدة، ويجد ApplyOver وظائف مناسبة في الخليج ومصر وعن بُعد، ويكتب خطاب "
                        "تقديم ويقدّم على الوظائف التي توافق عليها. مجاناً."),
        "h1": "انتهى زمن التقديم اليدوي",
        "lead": ("ارفع سيرتك الذاتية مرة واحدة. يجد ApplyOver الوظائف التي تناسبك فعلاً ويشرح السبب، ويكتب خطاب تقديم مخصصاً، "
                 "ويقدّم على الوظائف التي توافق عليها — في مواقع التوظيف للشركات وعبر البريد الإلكتروني وعلى LinkedIn."),
        "cta": "أنشئ حساباً مجانياً", "cta2": "كيف يعمل", "signin": "تسجيل الدخول", "pricing": "الأسعار", "guides": "أدلة",
        "mock_title": "وظائف اليوم المناسبة لك",
        "how_h": "كيف يعمل ApplyOver",
        "how": [("ارفع سيرتك الذاتية", "يقرأ الذكاء الاصطناعي مهاراتك وخبراتك ويقترح الوظائف المناسبة لك، ويمكنك تعديل كل شيء."),
                ("راجع الوظائف المقترحة", "كل صباح تصلك وظائف مقيّمة مع أسباب ملاءمتها، والمهارات الناقصة، وخطاب تقديم جاهز."),
                ("وافق — ونحن نقدّم", "إضافة المتصفح المجانية تملأ نماذج التقديم وترسلها. لا يُرسل أي طلب دون موافقتك.")],
        "feat_h": "كل ما تحتاجه للحصول على وظيفة أسرع",
        "features": [("مطابقة الوظائف بالذكاء الاصطناعي", "وظائف من مصادر متعددة تُقيَّم حسب سيرتك الذاتية، لا حسب الكلمات فقط."),
                     ("خطابات تقديم بالذكاء الاصطناعي", "خطاب مخصص لكل وظيفة، مبني فقط على خبرتك الحقيقية."),
                     ("إضافة التقديم التلقائي", "تملأ نماذج التقديم وترفع سيرتك الذاتية على Greenhouse وLever وWorkable وAshby وغيرها."),
                     ("فحص مجاني للسيرة الذاتية", "تقييم من 0 إلى 100 مع تحسينات يهتم بها مسؤولو التوظيف وأنظمة ATS."),
                     ("تحليل المهارات الناقصة", "اعرف المهارات الأكثر طلباً في وظائفك، ودورات مجانية لتعلمها."),
                     ("التحضير للمقابلة (Pro)", "أسئلة متوقعة لكل وظيفة مع نصائح مبنية على سيرتك الذاتية.")],
        "region_h": "مصمم للباحثين عن عمل في الخليج ومصر",
        "region": ("ابحث عن وظائف في السعودية والإمارات وقطر والكويت والبحرين وعُمان ومصر، أو وظائف عن بُعد حول العالم. "
                   "احفظ أي وظيفة من LinkedIn أو Bayt أو GulfTalent بنقرة واحدة واحصل على خطاب تقديم لها."),
        "trust_h": "صادق وآمن",
        "trust": [("لا يختلق خبرات", "الخطابات والإجابات تعتمد فقط على ما في سيرتك الذاتية."),
                  ("بياناتك محمية", "السير الذاتية مشفرة، ويمكنك تنزيل بياناتك أو حذفها في أي وقت."),
                  ("أنت المتحكم", "حدود يومية للتقديم، وعلى LinkedIn تضغط أنت زر الإرسال النهائي دائماً.")],
        "talent_h": "مهتم بمشاريع تقنية؟",
        "talent": ("ApplyOver خدمة مجانية من Barmageyat. ويمكنك اختيارياً الانضمام إلى قاعدة مواهب Barmageyat لترشيحك "
                   "لمشاريع تقنية مدفوعة ووظائف إسناد خارجي، ويمكنك الانسحاب في أي وقت."),
        "faq_h": "الأسئلة الشائعة",
        "final_h": "توقف عن ملء النماذج، وابدأ في الحصول على المقابلات", "final_cta": "ابدأ مجاناً",
        "footer": "ApplyOver خدمة مجانية من Barmageyat",
        "note": "خطة مجانية، بدون بطاقة دفع",
        "demo": {
            "label": "عرض متحرك: يقرأ ApplyOver السيرة الذاتية ويجد الوظائف المناسبة ويكتب خطاب التقديم ويرسل الطلب",
            "pause": "إيقاف العرض مؤقتاً", "play": "تشغيل العرض",
            "steps": ["يقرأ سيرتك الذاتية", "يجد الوظائف المناسبة", "يكتب خطاب التقديم", "يقدّم عند موافقتك"],
            "cv_title": "مهندس تقنية معلومات أول", "cv_sub": "10 سنوات خبرة، الرياض",
            "chips": ["Azure", "SQL Server", "C#", "ITIL", "قيادة الفريق", "الشبكات"],
            "tickets": [("92", "IT Operations Manager", "الرياض، عبر Greenhouse", "يطابق Azure وITIL وقيادة الفريق"),
                        ("86", "Cloud Infrastructure Lead", "عن بُعد، عبر Lever", "يطابق Azure والشبكات"),
                        ("71", "Solutions Architect", "دبي، عبر Workable", "ينقصك: Kubernetes")],
            "to": "إلى: فريق التوظيف، IT Operations Manager",
            "letter": ("Dear Hiring Team,\n\nOver the last ten years I've run IT operations for 24/7 sites — most recently "
                       "moving 120 servers to Azure with no downtime…"),
            "facts": "مكتوب فقط من المعلومات الموجودة في سيرتك الذاتية",
            "fields": [("الاسم الكامل", "✓ تم"), ("البريد الإلكتروني", "✓ تم"), ("السيرة الذاتية", "✓ CV.pdf"), ("خطاب التقديم", "✓ مرفق")],
            "send": "إرسال الطلب", "stamp": "تم التقديم",
        },
        "places_h": "مصمم للباحثين عن عمل في الخليج ومصر",
        "places": ["السعودية", "الإمارات", "قطر", "الكويت", "البحرين", "عُمان", "مصر", "عن بُعد"],
    },
}

FAQ = {
    "en": [
        ("Is ApplyOver free?", "Yes. The free plan includes job matching, AI match scores, AI cover letters, the CV check and "
         "auto-applying to a number of jobs each day. An optional Pro plan raises the limits and adds interview preparation."),
        ("Does ApplyOver apply to jobs automatically?", "It applies only to jobs you approve. On company career sites such as "
         "Greenhouse, Lever, Workable and Ashby the browser extension fills and submits the form. On LinkedIn it fills every step "
         "and you press the final Submit."),
        ("Which countries does ApplyOver cover?", "Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain, Oman and Egypt, plus remote jobs "
         "worldwide. You can also save any job page from LinkedIn, Bayt, GulfTalent or a company site."),
        ("Will the AI invent experience I don't have?", "No. Cover letters and answers to application questions use only the "
         "information in your CV. If it can't answer a question truthfully, it leaves it for you."),
        ("What is an ATS and can ApplyOver check my CV?", "An applicant tracking system (ATS) is software employers use to filter "
         "CVs. ApplyOver's free CV check scores your CV from 0 to 100 and shows what to fix, such as missing sections, "
         "missing keywords or achievements without numbers."),
        ("Is my data safe?", "Your CV is stored encrypted, we never sell your data, and you can download or delete all of it "
         "from Settings at any time."),
        ("Do I need to install anything?", "To apply automatically you add the free ApplyOver extension to Google Chrome or "
         "Microsoft Edge. Everything else works in the browser."),
        ("Is ApplyOver available in Arabic?", "Yes, the website is available in English and Arabic. Job applications and "
         "cover letters are written in English, which most employers in the region expect."),
    ],
    "ar": [
        ("هل ApplyOver مجاني؟", "نعم. الخطة المجانية تشمل مطابقة الوظائف، وتقييم الوظائف بالذكاء الاصطناعي، وخطابات التقديم، "
         "وفحص السيرة الذاتية، والتقديم التلقائي على عدد من الوظائف يومياً. وخطة Pro اختيارية ترفع الحدود وتضيف التحضير للمقابلات."),
        ("هل يقدّم ApplyOver على الوظائف تلقائياً؟", "يقدّم فقط على الوظائف التي توافق عليها. في مواقع توظيف الشركات مثل "
         "Greenhouse وLever وWorkable وAshby تملأ الإضافة النموذج وترسله. وعلى LinkedIn تملأ كل الخطوات وتضغط أنت زر الإرسال النهائي."),
        ("ما الدول التي يغطيها ApplyOver؟", "السعودية والإمارات وقطر والكويت والبحرين وعُمان ومصر، بالإضافة إلى الوظائف عن بُعد "
         "حول العالم. ويمكنك أيضاً حفظ أي وظيفة من LinkedIn أو Bayt أو GulfTalent أو موقع أي شركة."),
        ("هل يختلق الذكاء الاصطناعي خبرات ليست لدي؟", "لا. خطابات التقديم وإجابات أسئلة النماذج تعتمد فقط على المعلومات "
         "الموجودة في سيرتك الذاتية، وإذا لم يستطع الإجابة بصدق يتركها لك."),
        ("ما هو نظام ATS وهل يفحص ApplyOver سيرتي الذاتية؟", "نظام تتبع المتقدمين (ATS) برنامج تستخدمه الشركات لفرز السير "
         "الذاتية. يعطي فحص ApplyOver المجاني سيرتك تقييماً من 0 إلى 100 ويوضح ما يجب إصلاحه، مثل الأقسام أو الكلمات المفتاحية الناقصة."),
        ("هل بياناتي آمنة؟", "سيرتك الذاتية محفوظة بشكل مشفر، ولا نبيع بياناتك، ويمكنك تنزيلها أو حذفها كلها من الإعدادات في أي وقت."),
        ("هل أحتاج إلى تثبيت شيء؟", "للتقديم التلقائي تضيف إضافة ApplyOver المجانية إلى متصفح Chrome أو Edge، وكل شيء آخر يعمل في المتصفح."),
        ("هل ApplyOver متاح بالعربية؟", "نعم، الموقع متاح بالعربية والإنجليزية. أما طلبات التوظيف وخطابات التقديم فتُكتب "
         "بالإنجليزية كما يتوقع معظم أصحاب العمل في المنطقة."),
    ],
}

GUIDES = [
    {
        "slug": "ats-friendly-cv", "lang": "en", "pair": "ats-cv", "date": "2026-12-15",
        "title": "How to Make Your CV ATS-Friendly (Free Checklist)",
        "description": "What applicant tracking systems look for, the formatting that breaks them, and a free way to check your CV in a minute.",
        "body": """
<p>Most medium and large employers use an <strong>applicant tracking system (ATS)</strong> to collect and filter applications.
Before a recruiter reads your CV, the ATS has to read it correctly. These are the things that matter most.</p>
<h2>1. Use a simple layout</h2>
<p>Single-column layouts read best. Tables, text boxes, columns, icons and text inside images are often skipped or scrambled.
Use a PDF or Word file generated from a normal document — not a scan or a photo.</p>
<h2>2. Use standard section names</h2>
<p>Systems look for headings like <em>Summary</em>, <em>Experience</em>, <em>Education</em> and <em>Skills</em>.
Creative headings ("My journey") make it harder for software to find your experience.</p>
<h2>3. Match the words employers use</h2>
<p>If the job asks for "Kubernetes" and your CV says "container orchestration", a keyword search may miss you.
Mirror the exact names of tools, certifications and job titles — but only for skills you really have.</p>
<h2>4. Show results, not duties</h2>
<p>"Responsible for servers" tells little. "Migrated 120 servers to Azure with zero downtime" shows impact.
Aim for numbers in at least a third of your experience bullets: users, money, time, percentages.</p>
<h2>5. Dates and contact details</h2>
<p>Put your email, phone and LinkedIn URL at the top as plain text. Give every role a start and end date (month/year),
and mark your current job as "Present". Unexplained gaps raise questions — one line (study, freelance, family) helps.</p>
<h2>6. Keep personal details minimal</h2>
<p>Many international employers don't need your date of birth, marital status or passport number.
In the Gulf, nationality and visa status can still be useful — include them only if they help your application.</p>
<h2>Check your CV for free</h2>
<p>ApplyOver's <a href="/register">free CV check</a> scores your CV from 0 to 100 on these points, shows the exact lines to improve,
and compares your CV with the skills most requested in the jobs you want.</p>""",
    },
    {
        "slug": "auto-apply-jobs", "lang": "en", "pair": "auto-apply", "date": "2026-12-15",
        "title": "Auto-Apply to Jobs Without Hurting Your Chances",
        "description": "How to use AI job application tools responsibly: what to automate, what to review, and the mistakes that get candidates ignored.",
        "body": """
<p>Applying to jobs one form at a time can take hours a day. Automation helps — but sending hundreds of generic applications
usually lowers your response rate. Here is how to automate the boring parts and keep the quality high.</p>
<h2>Automate the search and the typing</h2>
<p>Good candidates for automation: finding new vacancies, filtering out roles that don't fit, filling in your name, contact
details and work history, and uploading your CV. ApplyOver does these for you and keeps answers you've given before.</p>
<h2>Review every job before it's sent</h2>
<p>Read the match reasons and the skill gaps. If a job needs three things you don't have, skip it. A smaller number of well-chosen
applications beats a large number of random ones. That's why ApplyOver only applies to jobs you approve.</p>
<h2>Tailor the cover letter</h2>
<p>A letter that connects two or three of your real achievements to the job's top requirements stands out.
Edit the AI draft: add one sentence about why this company interests you.</p>
<h2>Never let a tool invent experience</h2>
<p>Exaggerated CVs are discovered in interviews and reference checks. ApplyOver writes letters and answers only from what's in your CV,
and leaves questions it can't answer truthfully for you.</p>
<h2>Respect the rules of each site</h2>
<p>Some platforms, including LinkedIn, restrict automated tools. On LinkedIn, ApplyOver fills the Easy Apply steps and leaves the
final Submit to you, and daily limits keep your activity at a normal level.</p>
<h2>Track and follow up</h2>
<p>Keep a list of where you applied. If you hear nothing after one to two weeks, a short, polite follow-up to the recruiter can help.</p>
<p><a href="/register">Try ApplyOver free</a> — upload your CV and see today's matches in minutes.</p>""",
    },
    {
        "slug": "remote-it-jobs-middle-east", "lang": "en", "pair": None, "date": "2026-12-15",
        "title": "Remote IT Jobs from Saudi Arabia, the UAE & Egypt",
        "description": "Where remote IT roles are posted, how to filter for ones open to candidates in the Middle East, and how to stand out.",
        "body": """
<p>Remote work has opened international IT roles to candidates in the Gulf and Egypt — but many "remote" jobs are limited to
certain countries or time zones. These tips help you focus on the roles you can actually get.</p>
<h2>Read the location rules carefully</h2>
<p>Look for phrases like "remote — worldwide", "EMEA", "GMT±3" or a list of allowed countries. "Remote (US only)" usually means
the employer can only hire people living there. ApplyOver lets you set your target countries and include remote roles.</p>
<h2>Watch company career pages directly</h2>
<p>Many technology companies publish every opening on their own career boards (often on Greenhouse, Lever, Ashby or Workable).
These listings are up to date and apply directly to the employer. ApplyOver checks such boards daily.</p>
<h2>Show you can work across time zones</h2>
<p>Mention remote collaboration tools you've used, distributed teams you've worked with and the hours you can overlap with Europe
or other regions. Clear written English matters more in remote roles.</p>
<h2>Highlight the skills remote employers request most</h2>
<p>Cloud platforms, DevOps tooling, modern web frameworks and data skills appear often in remote IT listings. ApplyOver's skill-gap
report shows which skills appear most in <em>your</em> matched jobs, with free courses to close the gaps.</p>
<h2>Be ready for contracts</h2>
<p>Some international employers hire through contractor agreements or employer-of-record services. Know your preferred rate and
the paperwork you'd need, so you can answer quickly when asked.</p>
<p><a href="/register">Create a free ApplyOver account</a> and set "Remote" as a location to get matching roles every morning.</p>""",
    },
    {
        "slug": "ats-cv", "lang": "ar", "pair": "ats-friendly-cv", "date": "2026-12-15",
        "title": "كيف تجعل سيرتك الذاتية متوافقة مع أنظمة ATS",
        "description": "ما الذي تبحث عنه أنظمة تتبع المتقدمين، وأخطاء التنسيق التي تفسد قراءتها، وطريقة مجانية لفحص سيرتك في دقيقة.",
        "body": """
<p>تستخدم معظم الشركات المتوسطة والكبيرة <strong>نظام تتبع المتقدمين (ATS)</strong> لجمع الطلبات وفرزها.
وقبل أن يقرأ مسؤول التوظيف سيرتك، يجب أن يقرأها النظام بشكل صحيح. هذه أهم النقاط.</p>
<h2>1. استخدم تنسيقاً بسيطاً</h2>
<p>التنسيق بعمود واحد هو الأفضل. الجداول ومربعات النص والأعمدة والأيقونات والنصوص داخل الصور غالباً ما تُتجاهل أو تُقرأ بشكل خاطئ.
استخدم ملف PDF أو Word مُنشأ من مستند عادي، وليس صورة أو ملفاً ممسوحاً ضوئياً.</p>
<h2>2. استخدم أسماء أقسام معروفة</h2>
<p>تبحث الأنظمة عن عناوين مثل <em>Summary</em> و<em>Experience</em> و<em>Education</em> و<em>Skills</em>.
العناوين غير المألوفة تجعل العثور على خبرتك أصعب.</p>
<h2>3. استخدم نفس كلمات صاحب العمل</h2>
<p>إذا طلبت الوظيفة "Kubernetes" وكتبت أنت "إدارة الحاويات"، فقد لا يجدك البحث بالكلمات المفتاحية.
اكتب الأسماء الدقيقة للأدوات والشهادات والمسميات الوظيفية، ولكن فقط للمهارات التي تمتلكها فعلاً.</p>
<h2>4. اعرض النتائج لا المهام</h2>
<p>عبارة "مسؤول عن الخوادم" لا تقول الكثير، بينما "نقلت 120 خادماً إلى Azure دون توقف" تُظهر الأثر.
حاول أن تحتوي ثلث نقاط خبرتك على الأقل على أرقام: مستخدمون، أموال، وقت، نسب مئوية.</p>
<h2>5. التواريخ وبيانات التواصل</h2>
<p>ضع بريدك الإلكتروني ورقم هاتفك ورابط LinkedIn في الأعلى كنص عادي. واكتب تاريخ بداية ونهاية لكل وظيفة،
واكتب "Present" لوظيفتك الحالية. وإذا كانت هناك فجوة زمنية فسطر واحد يشرحها (دراسة، عمل حر، ظروف عائلية) يساعد كثيراً.</p>
<h2>افحص سيرتك مجاناً</h2>
<p>يعطي <a href="/register">فحص ApplyOver المجاني</a> سيرتك تقييماً من 0 إلى 100 بناءً على هذه النقاط، ويوضح الأسطر التي تحتاج إلى تحسين،
ويقارن سيرتك بالمهارات الأكثر طلباً في الوظائف التي تريدها.</p>""",
    },
    {
        "slug": "auto-apply", "lang": "ar", "pair": "auto-apply-jobs", "date": "2026-12-15",
        "title": "التقديم التلقائي على الوظائف دون الإضرار بفرصك",
        "description": "كيف تستخدم أدوات التقديم بالذكاء الاصطناعي بذكاء: ما الذي تتركه للأداة، وما الذي تراجعه بنفسك، والأخطاء التي تجعل الشركات تتجاهلك.",
        "body": """
<p>التقديم على الوظائف نموذجاً تلو الآخر قد يستغرق ساعات يومياً. الأتمتة تساعد، لكن إرسال مئات الطلبات العامة
يقلل غالباً من فرص الرد. إليك كيف تترك الجزء المُمل للأداة وتحافظ على جودة طلباتك.</p>
<h2>اترك البحث والكتابة للأداة</h2>
<p>ما يناسب الأتمتة: البحث عن الوظائف الجديدة، واستبعاد الوظائف غير المناسبة، وملء الاسم وبيانات التواصل والخبرات،
ورفع السيرة الذاتية. يقوم ApplyOver بكل ذلك ويحفظ إجاباتك السابقة ليعيد استخدامها.</p>
<h2>راجع كل وظيفة قبل الإرسال</h2>
<p>اقرأ أسباب الملاءمة والمهارات الناقصة. إذا كانت الوظيفة تتطلب ثلاثة أشياء لا تملكها فتجاوزها.
عدد أقل من الطلبات المختارة بعناية أفضل من عدد كبير عشوائي، ولهذا لا يقدّم ApplyOver إلا على الوظائف التي توافق عليها.</p>
<h2>خصّص خطاب التقديم</h2>
<p>الخطاب الذي يربط إنجازين أو ثلاثة من إنجازاتك الحقيقية بأهم متطلبات الوظيفة يلفت الانتباه.
عدّل المسودة وأضف جملة عن سبب اهتمامك بهذه الشركة.</p>
<h2>لا تسمح لأي أداة باختلاق خبرات</h2>
<p>المبالغة تنكشف في المقابلات والتحقق من المراجع. يكتب ApplyOver الخطابات والإجابات فقط مما في سيرتك الذاتية.</p>
<h2>احترم قواعد كل موقع</h2>
<p>بعض المنصات، ومنها LinkedIn، تقيّد الأدوات الآلية. على LinkedIn يملأ ApplyOver خطوات التقديم السهل ويترك لك زر الإرسال النهائي.</p>
<p><a href="/register">جرّب ApplyOver مجاناً</a> — ارفع سيرتك الذاتية وشاهد الوظائف المناسبة لك خلال دقائق.</p>""",
    },
]


def guide_path(g: dict) -> str:
    return f"/ar/guides/{g['slug']}" if g["lang"] == "ar" else f"/guides/{g['slug']}"


for _g in GUIDES:
    _g["path"] = guide_path(_g)


def find_guide(lang: str, slug: str) -> dict | None:
    return next((g for g in GUIDES if g["lang"] == lang and g["slug"] == slug), None)


def pair_of(g: dict) -> dict | None:
    if not g.get("pair"):
        return None
    return find_guide("en" if g["lang"] == "ar" else "ar", g["pair"])
