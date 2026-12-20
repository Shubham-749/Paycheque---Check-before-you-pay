"""Everything the customer reads that is NOT written by the AI.

The opening question, the offline questions, the warnings and the outcome
messages are fixed text. A bank's legal and compliance team would approve these
once, which matters because RBI's rules from 1 Jan 2027 count ignoring a
"specific, directed and clear" warning from the bank as customer negligence.
The AI only writes the follow-up questions.

Languages: "en" (English), "hi" (Hindi in Devanagari), "hinglish" (Hindi in
Roman script). The Hindi and Hinglish are a first draft: have a native speaker
check them before the demo.
"""

from __future__ import annotations

LANGUAGES = ("en", "hi", "hinglish")


def pick(texts: dict[str, str], language: str) -> str:
    return texts.get(language) or texts["en"]


# ------------------------------------------------------------------ the conversation

# Shown first, before any AI call, so the customer never waits for the opening.
OPENING = {
    "en": (
        "Before this payment goes, a quick safety check: two or three questions, under a minute. "
        "Who is this payment for, and what is it for?"
    ),
    "hinglish": (
        "Payment bhejne se pehle ek chhota sa safety check: do-teen sawaal, ek minute se kam. "
        "Yeh payment kisko aur kis liye bhej rahe hain?"
    ),
    "hi": (
        "भुगतान भेजने से पहले एक छोटी सी सुरक्षा जांच: दो-तीन सवाल, एक मिनट से कम। "
        "यह पैसा किसे और किस लिए भेज रहे हैं?"
    ),
}

# Used when the AI is unavailable (offline mode), and as a stand-in if the AI
# stops before the minimum number of questions. Asked of every customer in the
# same order, so they reveal nothing about why this payment was paused.
SCRIPTED_QUESTIONS = [
    OPENING,
    {
        "en": "How do you know them? Did anyone suggest or ask you to make this payment?",
        "hinglish": "Aap inhe kaise jaante hain? Kya kisi ne yeh payment karne ko kaha ya suggest kiya?",
        "hi": "आप इन्हें कैसे जानते हैं? क्या किसी ने यह भुगतान करने को कहा या सलाह दी?",
    },
    {
        "en": (
            "Has anyone asked you to keep this payment secret, stay on a call, "
            "or told you what to say to the bank?"
        ),
        "hinglish": (
            "Kya kisi ne aapko yeh payment kisi ko na batane, call par bane rehne, "
            "ya bank ko kya bolna hai, aisa kuch kaha hai?"
        ),
        "hi": (
            "क्या किसी ने आपसे यह भुगतान किसी को न बताने, कॉल पर बने रहने, "
            "या बैंक से क्या कहना है, ऐसा कुछ कहा है?"
        ),
    },
]

THANKS = {
    "en": "Thank you.",
    "hinglish": "Shukriya.",
    "hi": "धन्यवाद।",
}

# ------------------------------------------------------------------ warnings

# Which warning goes with which cue. Order matters: earlier warnings are shown first.
WARNING_FOR_CUE = {
    "AUTHORITY_CALLER": "COERCION",
    "THREAT_OR_ARREST": "COERCION",
    "STAY_ON_CALL": "COERCION",
    "SAFE_ACCOUNT": "COERCION",
    "SECRECY": "COERCION",
    "REMOTE_HELPER": "REMOTE",
    "PROMISED_RETURNS": "INVESTMENT",
    "FEE_TO_RELEASE": "FEE",
    "TOLD_WHAT_TO_SAY": "COACHED",
    "UNMET_PAYEE": "GENERAL",
    "URGENCY": "GENERAL",
}
WARNING_ORDER = ["COERCION", "REMOTE", "INVESTMENT", "FEE", "COACHED", "GENERAL"]
MAX_WARNINGS = 2

WARNINGS = {
    "COERCION": {
        "en": (
            "Police, CBI, customs, courts, the RBI and banks never ask anyone to pay money, "
            "stay on a video call, or move money to a 'safe account' to be checked, and they "
            "don't threaten arrest over the phone. There is no such thing as a 'digital arrest'. "
            "If someone is telling you this, end the call now."
        ),
        "hinglish": (
            "Police, CBI, customs, court, RBI ya bank kabhi bhi paise bhejne, video call par bane rehne, "
            "ya 'safe account' mein paise daalne ko nahi kehte, aur phone par giraftari ki dhamki nahi dete. "
            "'Digital arrest' jaisi koi cheez nahi hoti. Agar koi aisa keh raha hai, to abhi call kaat dijiye."
        ),
        "hi": (
            "पुलिस, सीबीआई, कस्टम, अदालत, आरबीआई या बैंक कभी भी पैसे भेजने, वीडियो कॉल पर बने रहने, "
            "या जांच के लिए 'सुरक्षित खाते' में पैसे डालने को नहीं कहते, और फ़ोन पर गिरफ़्तारी की धमकी नहीं देते। "
            "'डिजिटल अरेस्ट' जैसी कोई चीज़ नहीं होती। अगर कोई ऐसा कह रहा है, तो अभी कॉल काट दीजिए।"
        ),
    },
    "REMOTE": {
        "en": (
            "Your bank will never ask you to install an app, share your screen or tell anyone an OTP. "
            "If someone asked you to, stop sharing your screen and uninstall the app."
        ),
        "hinglish": (
            "Aapka bank kabhi bhi app install karne, screen share karne ya OTP batane ko nahi kehta. "
            "Agar kisi ne kaha hai, to screen share band kijiye aur woh app hata dijiye."
        ),
        "hi": (
            "आपका बैंक कभी भी ऐप इंस्टॉल करने, स्क्रीन शेयर करने या ओटीपी बताने को नहीं कहता। "
            "अगर किसी ने कहा है, तो स्क्रीन शेयर बंद कीजिए और वह ऐप हटा दीजिए।"
        ),
    },
    "INVESTMENT": {
        "en": (
            "No genuine investment guarantees high returns, and no real job makes you pay "
            "before you can withdraw your earnings. Money sent to schemes like this is rarely recovered."
        ),
        "hinglish": (
            "Koi bhi asli investment pakka zyada munafa guarantee nahi karta, aur koi asli kaam "
            "kamai nikalne se pehle paise nahi maangta. Aisi schemes mein gaye paise aksar wapas nahi milte."
        ),
        "hi": (
            "कोई भी असली निवेश पक्का ज़्यादा मुनाफ़ा गारंटी नहीं करता, और कोई असली काम "
            "कमाई निकालने से पहले पैसे नहीं माँगता। ऐसी योजनाओं में गए पैसे अक्सर वापस नहीं मिलते।"
        ),
    },
    "FEE": {
        "en": (
            "Courier companies, customs, lotteries and lenders don't ask for fees to be paid to a "
            "person's UPI ID or account. A fee to release a parcel, prize, refund or loan is a common trick."
        ),
        "hinglish": (
            "Courier company, customs, lottery ya loan dene wale kisi vyakti ke UPI ID ya account mein "
            "fees nahi mangwaate. Parcel, inaam, refund ya loan chhudwane ke liye fees maangna ek aam chaal hai."
        ),
        "hi": (
            "कूरियर कंपनी, कस्टम, लॉटरी या लोन देने वाले किसी व्यक्ति के यूपीआई आईडी या खाते में "
            "शुल्क नहीं मँगवाते। पार्सल, इनाम, रिफ़ंड या लोन छुड़वाने के लिए शुल्क माँगना एक आम चाल है।"
        ),
    },
    "COACHED": {
        "en": "Anyone who tells you what to say to your bank is trying to get past the checks that protect you.",
        "hinglish": "Jo bhi aapko bank se kya bolna hai yeh sikha raha hai, woh aapki suraksha ki jaanch se bachna chahta hai.",
        "hi": "जो भी आपको बैंक से क्या कहना है यह सिखा रहा है, वह आपकी सुरक्षा की जांच से बचना चाहता है।",
    },
    "GENERAL": {
        "en": (
            "Payments like this are sometimes made under pressure from someone else. "
            "Take a moment, and talk to someone you trust before you pay."
        ),
        "hinglish": (
            "Aise payment kabhi-kabhi kisi aur ke dabaav mein kiye jaate hain. "
            "Thoda rukiye, aur paise bhejne se pehle kisi bharosemand vyakti se baat kar lijiye."
        ),
        "hi": (
            "ऐसे भुगतान कभी-कभी किसी और के दबाव में किए जाते हैं। "
            "थोड़ा रुकिए, और पैसे भेजने से पहले किसी भरोसेमंद व्यक्ति से बात कर लीजिए।"
        ),
    },
}

HELPLINE = {
    "en": "If you think someone is cheating you, call 1930 or report it at cybercrime.gov.in.",
    "hinglish": "Agar aapko lagta hai ki koi aapke saath dhokha kar raha hai, to 1930 par call kijiye ya cybercrime.gov.in par report kijiye.",
    "hi": "अगर आपको लगता है कि कोई आपके साथ धोखा कर रहा है, तो 1930 पर कॉल कीजिए या cybercrime.gov.in पर शिकायत कीजिए।",
}


def pick_warnings(cue_codes: list[str] | None) -> list[str]:
    """Warning ids to show for these cues, most important first. GENERAL when there are none."""
    wanted = {WARNING_FOR_CUE[c] for c in (cue_codes or []) if c in WARNING_FOR_CUE}
    ordered = [w for w in WARNING_ORDER if w in wanted]
    return ordered[:MAX_WARNINGS] or ["GENERAL"]


# ------------------------------------------------------------------ outcome messages

OUTCOME = {
    "ALLOW": {
        "en": "Thank you. Your payment is on its way.",
        "hinglish": "Shukriya. Aapka payment bhej diya gaya hai.",
        "hi": "धन्यवाद। आपका भुगतान भेज दिया गया है।",
    },
    "HOLD": {
        "en": "We've paused this payment for a few hours to keep you safe. You can cancel it at any time.",
        "hinglish": "Aapki suraksha ke liye humne yeh payment kuch ghanton ke liye rok diya hai. Aap ise kabhi bhi cancel kar sakte hain.",
        "hi": "आपकी सुरक्षा के लिए हमने यह भुगतान कुछ घंटों के लिए रोक दिया है। आप इसे कभी भी रद्द कर सकते हैं।",
    },
    "ESCALATE": {
        "en": "We've paused this payment. Someone from the bank will call you on your registered number.",
        "hinglish": "Humne yeh payment rok diya hai. Bank se koi aapko aapke registered number par call karega.",
        "hi": "हमने यह भुगतान रोक दिया है। बैंक से कोई आपको आपके रजिस्टर्ड नंबर पर कॉल करेगा।",
    },
}

TRUSTED_CONTACT_NOTE = {
    "en": "We've also let {contact} know.",
    "hinglish": "Humne {contact} ko bhi bata diya hai.",
    "hi": "हमने {contact} को भी बता दिया है।",
}

# The customer's answer to the warning is part of the record (RBI directions, para 76H).
RESPONSE_CANCEL = {"en": "Cancel this payment", "hinglish": "Payment cancel karein", "hi": "भुगतान रद्द करें"}
RESPONSE_READ = {"en": "I've read this", "hinglish": "Maine padh liya", "hi": "मैंने पढ़ लिया"}
SKIP_CHECK = {"en": "Skip the check", "hinglish": "Check skip karein", "hi": "जांच छोड़ें"}
CANCELLED = {
    "en": "Payment cancelled. No money has left your account.",
    "hinglish": "Payment cancel ho gaya. Aapke account se koi paisa nahi gaya.",
    "hi": "भुगतान रद्द हो गया। आपके खाते से कोई पैसा नहीं गया।",
}
