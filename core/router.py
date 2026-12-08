"""Pure-Python helpers (no heavy imports) so they can be unit-tested quickly."""
import re

# ---------- Routing ----------

TEMPLATE_ACTION = r"\b(generate|draft|write|create|prepare|rédige\w*|redige\w*|génère\w*|genere\w*|crée\w*|cree\w*)\b"
TEMPLATE_DOC = (r"\b(policy|policies|notice|agreement|dpa|contract|form|letter|register|clause|"
                r"politique|contrat|registre|mentions?|formulaire|lettre)\b")
TEMPLATE_DIRECT = r"\btemplates?\b|\bmod[eè]les?\b"

COMPLIANCE_PATTERNS = [
    r"\bcompliant\b", r"\bconforme\b", r"\bconformes\b",
    r"\bam i\b", r"\bare we\b", r"\bcan we\b", r"\bcan i\b",
    r"\bis (it|this|that) (legal|allowed|permitted|ok|okay)\b",
    r"\ballowed\b", r"\bpermitted\b", r"\bautoris[ée]\w*\b", r"\best[- ]ce (légal|legal)\b",
]

RISK_PATTERNS = [
    r"\bassess\w*", r"\baudit\w*", r"\bevaluat\w*", r"\banaly[sz]\w*",
    r"\brisk (assessment|analysis|level|score)\b", r"\brisky\b",
    r"\bvulnerab\w*", r"\bthreats?\b", r"\bdangers?\b",
    r"\bquels? (sont )?les risques\b", r"\brisques? (si|en cas|li[ée]s?|de ne pas)\b",
    r"\bévalu\w*", r"\bevalu\w*",
]

VAGUE_PATTERNS = [
    r"^(is|are) (my|our) (company|business|site|website|app|startup)( \w+)?\s*(ok|okay|fine|good|safe|compliant)?\??$",
    r"^(est[- ]ce que )?(mon|notre) (entreprise|site|société|soci[ée]t[ée])\s*\w*\s*\??$",
]


def _any(patterns, text):
    return any(re.search(p, text) for p in patterns)


def is_too_vague(question: str) -> bool:
    q = question.lower().strip()
    if len(q.split()) < 3:
        return True
    return _any(VAGUE_PATTERNS, q)


def route_question(question: str) -> str:
    """Return one of: 'vague', 'template', 'compliance', 'risk', 'search'."""
    if is_too_vague(question):
        return "vague"

    q = question.lower()
    # "non-compliance" / "non-compliant" must NOT trigger the compliance tool
    q = re.sub(r"\bnon[- ]?compli\w*", " ", q)
    q = re.sub(r"\bnon[- ]?conform\w*", " ", q)

    if re.search(TEMPLATE_DIRECT, q) or (
        re.search(TEMPLATE_ACTION, q) and re.search(TEMPLATE_DOC, q)
    ):
        return "template"
    if _any(COMPLIANCE_PATTERNS, q):
        return "compliance"
    if _any(RISK_PATTERNS, q):
        return "risk"
    return "search"


# ---------- Risk score ----------

def extract_risk_score(text: str):
    """Return an int 1-10, or None if the model did not give a usable score."""
    patterns = [
        r"overall risk score\W{0,6}(\d{1,2})\b",
        r"risk score\W{0,6}(\d{1,2})\b",
        r"\b(\d{1,2})\s*/\s*10\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            score = int(match.group(1))
            if 1 <= score <= 10:
                return score
    return None