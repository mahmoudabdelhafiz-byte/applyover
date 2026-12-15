"""Consent wording shown at sign-up and in Settings (English + Arabic).
Change the text -> bump consent_version in config.yaml so new consents are recorded against the new wording.
Have a data-protection lawyer review this wording before launch."""

CONSENTS = {
    "service": {
        "required": True,
        "en": ("I agree to the Terms and Privacy Policy, and allow ApplyOver (operated by Barmageyat) to process "
               "my CV, profile and job preferences to find jobs, prepare cover letters and submit the applications I approve, "
               "and to produce anonymous, aggregated job-market statistics. "
               "ApplyOver is free and shows promotions for Barmageyat products inside the app."),
        "ar": ("أوافق على شروط الاستخدام وسياسة الخصوصية، وأسمح لـ ApplyOver (التي تديرها Barmageyat) بمعالجة سيرتي "
               "الذاتية وبيانات ملفي وتفضيلاتي الوظيفية للبحث عن الوظائف وإعداد خطابات التقديم وإرسال الطلبات التي أوافق عليها، "
               "ولإعداد إحصاءات مجمّعة ومجهولة الهوية عن سوق العمل. "
               "الخدمة مجانية وتعرض إعلانات لمنتجات Barmageyat داخل التطبيق."),
    },
    "talent_pool": {
        "required": False,
        "en": ("Optional — add me to the Barmageyat talent pool. Barmageyat may view my profile and CV and contact me "
               "about paid IT projects and outsourcing roles with its clients. I can withdraw at any time."),
        "ar": ("اختياري — أضفني إلى قاعدة مواهب Barmageyat. يجوز لـ Barmageyat الاطلاع على ملفي وسيرتي الذاتية "
               "والتواصل معي بشأن مشاريع تقنية مدفوعة ووظائف إسناد خارجي لدى عملائها. يمكنني سحب هذه الموافقة في أي وقت."),
    },
    "marketing": {
        "required": False,
        "en": "Optional — email me news and offers about other Barmageyat products. I can unsubscribe at any time.",
        "ar": "اختياري — أرسلوا لي أخبار وعروض منتجات Barmageyat الأخرى عبر البريد الإلكتروني. يمكنني إلغاء الاشتراك في أي وقت.",
    },
}
