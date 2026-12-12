"""Title -> role classification and name/title cleanup helpers."""
import re

# subjects and programs a supervisor or director leads ("Director of Fine Arts", "Athletic Director").
# Coordinators, department chairs, coaches and deans are left out on purpose: often teachers with extra duties.
SUBJ = (r"athletics?|guidance|(school\s+)?counseling( services)?|fine (and performing )?arts|performing arts|visual arts|arts?|"
        r"music|band|choral|mathematics|math|science|stem|steam|english( language arts)?|ela|language arts|literacy|reading|"
        r"humanities|social studies|history|world languages?|foreign languages?|bilingual( education)?|esl|ell|"
        r"english (language )?learners?|multilingual( learners)?|gifted( and talented)?|advanced academics|"
        r"career( and technical)?( education)?|cte|career technical education|physical education|health( and physical education)?|"
        r"student activities|activities|early childhood|pre-?k|special programs|federal programs|title i|"
        r"assessment|testing|accountability|library( services)?|media services|nursing|health services|"
        r"school improvement|professional (learning|development)|elementary (education|curriculum)|secondary (education|curriculum)|"
        r"instructional technology|educational technology|dual language|equity|community education|adult education|summer school")

ROLE_PATTERNS = [
    ("superintendent", r"\b(assistant|associate|deputy|interim|acting)?\s*superintendent\b"),
    ("principal", r"^(?!.*\bassistant\b)(?!.*\bvice\b).*\bprincipal\b"),
    ("assistant_principal", r"\b(assistant|vice|associate)\s+principal\b"),
    ("central_office", r"\b(business administrator|board secretary|chief\s+\w+\s+officer|"
                       r"director of (human resources|curriculum|personnel|special (education|services)|"
                       r"pupil personnel|student services|technology|operations|finance|instruction|"
                       r"secondary education|elementary education)|"
                       r"human resources director|chief academic officer|chief financial officer)\b"),
    ("supervisor", r"\bsupervisor\b|"
                   r"\bdirector\s*(of|for|,|-|\u2013)\s*(the\s+)?(" + SUBJ + r")\b|"
                   r"\b(" + SUBJ + r")\s+(program\s+)?director\b"),
]
_COMPILED = [(r, re.compile(p, re.I)) for r, p in ROLE_PATTERNS]

# Titles that contain role words but aren't administrators teachers would rate
EXCLUDE = re.compile(r"(?<!board )(?<!board/)\bsecretary\b(?! (of|to) the board)|\b(secretary to|administrative assistant|assistant to|clerk|"
                     r"principal'?s? (secretary|office)|bus|custodial|custodian|cafeteria|aide|"
                     r"buildings?|grounds|facilities|maintenance|transportation|food service|nutrition|"
                     r"security|payroll|purchasing|accounts|meet the|message from|welcome from|office of the|confidential|administrative (asst|assistant)|asst\.? to)\b|'s (welcome|corner|message|page|desk|blog)\b", re.I)

ROLE_LABELS = {
    "superintendent": "Superintendent",
    "principal": "Principal",
    "assistant_principal": "Assistant principal",
    "central_office": "Central office",
    "supervisor": "Supervisor / chair",
}

# Supervisors of non-teaching staff aren't school leaders (owner's rule)
_NONTEACH = (r"food services?|(school )?safety( officer)?|enrollment( specialist)?|student|lunch|recess|playground|"
             r"family (and |& )?(student |community )?engagement|warehouse|print shop|mail")
# only the phrase itself is removed ("Food Services Supervisor", "Supervisor, Food Services"); the rest of the title still counts
SUP_EXCLUDE = re.compile(r"\b(" + _NONTEACH + r")\s+supervisor\b|\bsupervisor\s*(of|for|,|-|–)\s*(the\s+)?(" + _NONTEACH.replace("|student|", "|") + r")\b", re.I)
_SUP_RX = dict(_COMPILED)["supervisor"]


def classify(title: str):
    t = " ".join((title or "").split())
    t = re.sub(r"\bass'?t\.?(?=\s)|\basst\.?(?=\s)", "Assistant", t, flags=re.I)
    if not t or EXCLUDE.search(t):
        return None
    for role, rx in _COMPILED:
        if rx.search(t):
            if role == "supervisor" and SUP_EXCLUDE.search(t) and not _SUP_RX.search(SUP_EXCLUDE.sub(" ", t)):
                return None
            return role
    return None

# Words that show up in page headings, links and school names but not in people's names
NON_NAME = set("""
schools school public township district academy sheet sheets form forms activities curricular direction
directions home tutoring time meet the of and for calendar menu schedule staff board education services
department office center program programs high middle elementary intermediate primary county city borough
regional charter vocational technical news events resources parents students welcome about contact history
english math science music health physical world language languages special guidance counseling athletics
library media technology transportation food nutrition payroll human curriculum instruction assessment
registration enrollment employment policy policies handbook report annual budget minutes agenda quick links
login portal search more read view click here information info updates community family families after care
lunch safety nurse superintendent principal assistant vice supervisor director coordinator administrator
administration administrators secretary business team our faculty directory leadership message welcome
appointment date legal notice notices rss feed corner newsletter archive archives upcoming posted updated documents
faq social follow subscribe video photo gallery press release job jobs careers openings menus
operations highschool list strategic plans plan section this horizons skip sidebar navigation main content
learning assignments graduate profile anti bullying specialist campus facebook twitter instagram youtube
linkedin schedules administrative contracts collapse expand all goal goals statement title ix officer
jointure commission mission vision values employee benefits application download print share email
phone fax address map location hours closing delayed opening weather emergency wellness liaison
compliance affirmative harassment intimidation previous next back top translate accessibility sitemap
overview mental testing data dashboard portal powerschool genesis
first last name names numbers number grid element link timesheet timesheets honor roll issue inside awards
communications access recordings meeting meetings water lead connection action supervising accountant
classroom teacher teachers competency chaperones murals intra mckinney vento trainer athletic adult secondary
post manager well being offices blog beacon children come where
student life passport complex club parent parents house slider advance thanksgiving giving tree voice mail
principally speaking newsletter newsletters hub multicultural night ave avenue building admin
""".split())

NAME_RX = re.compile(
    r"^(?:(?:Dr|Mr|Mrs|Ms|Mx)\.?\s+)?"
    r"[A-Z][a-zA-Z'\-]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-zA-Z'\-]+){1,3}"
    r"(?:,?\s+(?:Ed\.?D|Ph\.?D|Jr|Sr|III|II)\.?)?$"
)

def looks_like_name(s: str) -> bool:
    s = " ".join((s or "").split())
    if not (4 <= len(s) <= 60) or classify(s):
        return False
    words = re.findall(r"[a-z']+", s.lower())
    if any(w in NON_NAME for w in words):
        return False
    return bool(NAME_RX.match(s))

def name_key(s: str) -> str:
    """'Michael D. Kuchar' and 'Michael Kuchar' -> 'michael kuchar'"""
    w = [x for x in re.findall(r"[a-z'\-]+", s.lower()) if len(x) > 1 and x not in ("jr", "sr", "ii", "iii", "cpa", "edd", "phd")]
    return " ".join(sorted(w))   # also merges "Cipollini Christine" with "Christine Cipollini"

def clean_name(s: str) -> str:
    s = " ".join(s.split())
    s = re.sub(r",?\s+(CPA|SFO|RSBA)\.?$", "", s)
    s = re.sub(r"^(Dr|Mr|Mrs|Ms|Mx)\.?\s+", "", s)
    s = re.sub(r",?\s+(Ed\.?D|Ph\.?D)\.?$", "", s)
    return s.strip(" ,")

def clean_title(t: str) -> str:
    t = " ".join((t or "").split())
    t = re.sub(r"\(\s*ext\.?[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"\b(ext\.?|x)\s*\d{3,5}\b", "", t, flags=re.I)
    t = re.sub(r"\S+@\S+", "", t)
    t = re.sub(r"\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}", "", t)
    return " ".join(t.split()).strip(" ,;:&/|-–")[:120]

def fix_split_name(name: str, title: str):
    """'Amy Horan' + 'Smith, Supervisor of ...' -> 'Amy Horan-Smith', 'Supervisor of ...'
    'Appointment Date' + 'Morgan Cassella, Supervisor of ...' -> 'Morgan Cassella', 'Supervisor of ...'"""
    m = re.match(r"^(.{4,60}?),\s+(.+)$", title or "")
    if m and looks_like_name(m.group(1)) and classify(m.group(2)) and not looks_like_name(name):
        return clean_name(m.group(1)), m.group(2)
    m = re.match(r"^([A-Z][a-z'A-Z]+),\s+(.+)$", title or "")
    if m and m.group(1).lower() not in NON_NAME and classify(m.group(2)):
        return f"{name}-{m.group(1)}", m.group(2)
    return name, title
