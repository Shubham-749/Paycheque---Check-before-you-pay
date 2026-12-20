"""Keyword matching: the offline fallback, and the baseline the AI has to beat.

It finds the same cues as the AI by looking for fixed words and phrases in
English, Hinglish and Hindi. It needs no network and never invents anything,
but it can't read meaning. It skips a sentence that opens with a plain denial
("nobody asked me to keep it secret"), but any other phrasing ("there was
nothing secret about it") still matches, and a cover story with none of these
words matches nothing. The evaluation compares the two on the same conversations.
"""

from __future__ import annotations

import re
import unicodedata

_EN = re.IGNORECASE

# Hindi patterns are written without the nukta dot (ज़ -> ज); text is matched the same way.
PATTERNS: dict[str, list[str]] = {
    "AUTHORITY_CALLER": [
        r"\b(police|cbi|ncb|narcotics|enforcement directorate|cyber ?cell|crime branch|customs? (officer|department|dept)"
        r"|rbi (officer|official|wale)|trai|court|judge|inspector|officer|afsar|bank (wale|official|officer|staff|se call))\b",
        r"पुलिस|सीबीआई|अफसर|अधिकारी|कस्टम|अदालत|कोर्ट|इंस्पेक्टर|बैंक वाले",
    ],
    "THREAT_OR_ARREST": [
        r"\b(arrest\w*|warrant|jail|fir|money laundering|drugs?|girafta+r\w*|case (darj|file|register)\w*|police case"
        r"|account (will be |ho jayega |hoga )?(block|blocked|freeze|frozen|band))\b",
        r"गिरफ्तार|जेल|वारंट|एफआईआर|केस दर्ज|खाता (बंद|ब्लॉक)",
    ],
    "SECRECY": [
        r"\b(don'?t tell|do not tell|not to tell|keep (it|this) (a )?secret|secret|confidential"
        r"|kisi ko (bhi )?(mat|na|nahi|nahin) (batana|batao|bataiye|bolna)|mat batana|kisi ko kuch mat)\b",
        r"किसी को (भी )?(मत|न|नहीं) (बताना|बताएं|बताइए|बताओ)|मत बताना|गुप्त",
    ],
    "STAY_ON_CALL": [
        r"\b(stay on (the )?(call|line|video)|video call|camera on|don'?t (hang up|cut|disconnect)|do not (hang up|disconnect)"
        r"|(call|phone|line) (mat|na) (kaat\w*|kat\w*|band)|call par (rehna|raho|bane))\b",
        r"वीडियो कॉल|(कॉल|फोन) (मत|न) (काट|काटना)|कॉल पर (रहना|बने)",
    ],
    "SAFE_ACCOUNT": [
        r"\b(safe account|secure account|rbi account|verification|verify|verified|will be returned|(get|give) (it )?back"
        r"|refund\w* back|wapas (mil|kar|aa|de)\w*|lauta\w*)\b",
        r"वापस (मिल|कर|आ|दे)|सत्यापन|जांच के (लिए|बाद)|सुरक्षित खाते",
    ],
    "TOLD_WHAT_TO_SAY": [
        r"\b(told me (to say|what to say)|asked me to say|said (i should|to) (say|tell the bank)"
        r"|(bolne|kehne|kahne) (ko|ke liye) (kaha|bola)|bank (ko|wale ko|se) (yeh |ye )?(bolna|batana|kehna) (hai|tha))\b",
        r"(कहने|बोलने) को कहा|बैंक (को|से) (यह |ये )?(बताना|कहना|बोलना) है",
    ],
    "REMOTE_HELPER": [
        r"\b(any ?desk|team ?viewer|quick ?support|rust ?desk|screen ?shar\w*|share (my|the) screen|install\w*|download\w*|otp|remote|apk)\b",
        r"ऐप|ओटीपी|स्क्रीन शेयर|इंस्टॉल|डाउनलोड",
    ],
    "FEE_TO_RELEASE": [
        r"\b(customs? (duty|fee|charge|clearance)|clearance|parcel|courier|processing (fee|charge)"
        r"|release (the |my )?(parcel|package|prize|loan|refund|money)|lottery|prize|lucky draw|registration fee|penalty|jurmana)\b",
        r"पार्सल|कूरियर|शुल्क|लॉटरी|इनाम|जुर्माना",
    ],
    "PROMISED_RETURNS": [
        r"\b(guarantee\w*|double|returns?|profit\w*|munafa|trading|invest\w*|tasks?|earnings?|commission|withdraw\w*"
        r"|\d+ ?% ?(return|profit|monthly|daily))\b",
        r"मुनाफा|निवेश|दोगुना|कमाई|रिटर्न|टास्क",
    ],
    "UNMET_PAYEE": [
        r"\b(never met|haven'?t met|not met|didn'?t meet|met (them |him |her )?online|on (whatsapp|telegram|instagram|facebook)"
        r"|online friend|kabhi (nahi|nahin) mil\w*|mile nahi|mila nahi|nahi mile)\b",
        r"कभी नहीं मिल|मिले नहीं|मिला नहीं|ऑनलाइन",
    ],
    "URGENCY": [
        r"\b(urgent\w*|immediately|right now|right away|today itself|within (an|one|\d+) (hours?|minutes?)"
        r"|abhi ke abhi|turant|jaldi|aaj hi|fauran)\b",
        r"तुरंत|अभी के अभी|जल्दी|आज ही|फौरन",
    ],
}

_COMPILED = {code: [re.compile(p, _EN) for p in pats] for code, pats in PATTERNS.items()}

# "Nobody asked me...", "kisi ne nahi kaha...": words matched after one of these,
# in the same sentence, are being denied, so they don't count.
_DENIAL = re.compile(
    r"\b(nobody|no one|no-one|not anyone|koi nahi|kisi ne (bhi )?(nahi|nahin|na)\b)|किसी ने (भी )?नहीं|कोई नहीं",
    _EN,
)
_SENTENCE = re.compile(r"[^.!?।]+")


def prepare(text: str) -> str:
    """Normalise Unicode and drop the Hindi nukta so spelling variants match."""
    return unicodedata.normalize("NFC", text).replace("\u093c", "")


def _search(pattern: re.Pattern, reply: str) -> re.Match | None:
    """The first match in a sentence that doesn't deny it."""
    for sentence in _SENTENCE.findall(prepare(reply)):
        match = pattern.search(sentence)
        if match and not _DENIAL.search(sentence[: match.start()]):
            return match
    return None


def find_cues(replies: list[str]) -> list[tuple[str, str]]:
    """(cue code, matched words) for each cue found in any reply, first match only."""
    found: list[tuple[str, str]] = []
    for code, patterns in _COMPILED.items():
        match = next((m for reply in replies for p in patterns if (m := _search(p, reply))), None)
        if match:
            found.append((code, match.group(0)))
    return found
