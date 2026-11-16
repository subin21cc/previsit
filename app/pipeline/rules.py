"""규칙 기반 처리(오프라인 모드이자 LLM 결과의 안전장치).

LLM 이 꺼져 있어도 문진이 끝까지 돌아가도록 하고,
LLM 이 켜져 있을 때도 '모름→없음' 같은 위험한 변환은 여기 규칙으로 되돌린다.
"""
from __future__ import annotations

import re

# ---------------- 응급 신호 ----------------
# (패턴, 이유) — 하나라도 걸리고 바로 뒤가 부정("안/않/없")이 아니면 응급.
EMERGENCY_PATTERNS: list[tuple[str, str]] = [
    (r"가슴.{0,8}(아프|아파|통증|답답|조여|조이|짓눌|쥐어짜|뻐근|터질)", "흉통·가슴 답답함"),
    (r"식은\s?땀", "식은땀"),
    (r"숨(이|을|쉬기|쉬는\s?게)?\s?.{0,4}(차|막히|막혀|못\s?쉬|힘들|가빠|가쁘)", "호흡 곤란"),
    (r"(한쪽|반쪽|오른쪽|왼쪽|한\s?쪽).{0,10}(마비|힘이\s?(빠|안\s?들|없)|안\s?움직|감각이\s?없)", "한쪽 마비·힘 빠짐"),
    (r"(입|얼굴).{0,6}(돌아가|비뚤|삐뚤)", "안면 비대칭"),
    (r"말이.{0,4}(어눌|안\s?나와|꼬이|꼬여|잘\s?안\s?돼)|발음이.{0,4}(이상|꼬)", "말 어눌함"),
    (r"피를\s?토|토(했|한|하).{0,8}피|피가\s?섞여.{0,4}(토|나와)|각혈|피를\s?(쏟|게우)", "토혈·각혈"),
    (r"(머리|두통).{0,12}(갑자기|벼락|태어나서\s?처음|난생\s?처음|깨질\s?듯|제일\s?심한)", "갑작스러운 극심한 두통"),
    (r"(갑자기|벼락).{0,10}(머리|두통).{0,6}(아프|아파|깨질)", "갑작스러운 극심한 두통"),
    (r"(정신을|의식을)\s?(잃|놓)|기절|쓰러졌|쓰러져", "의식 소실"),
    (r"죽고\s?싶|자살|목숨을\s?끊", "자해 위험"),
]
_NEG_AFTER = re.compile(r"^.{0,3}(안\s|않|없|아니)")


def detect_emergency(text: str) -> tuple[bool, str]:
    for pat, reason in EMERGENCY_PATTERNS:
        for m in re.finditer(pat, text):
            span = text[m.start():m.end()]
            tail = text[m.end(): m.end() + 6]
            if re.search(r"(안\s|않|없)", span) and reason not in ("한쪽 마비·힘 빠짐", "말 어눌함"):
                continue
            if _NEG_AFTER.match(tail):
                continue
            return True, reason
    return False, ""


# ---------------- 응답 분류 ----------------
UNKNOWN_RE = re.compile(r"((말|대답)을?\s?못\s?하|모르시|모르겠|몰라|모름|모르고|기억이?\s?(잘\s?)?안\s?나|기억이?\s?없|(라고|하기|하긴)\s?(하긴\s?)?어려|애매|생각이\s?안\s?나|글쎄|헷갈)")
DECLINE_RE = re.compile(r"(말하고\s?싶지\s?않|말\s?안\s?할|말하기\s?싫|말하기가\s?좀|넘어갈|넘어가|패스|대답\s?안|대답하기\s?싫|말씀\s?안\s?드|말\s?안\s?하고|건너뛸|건너뛰|비밀)")
NONE_RE = re.compile(r"(없어요|없습니다|없음|없네요|없고요|없어|없는\s?것\s?같|없던데|아니요|아뇨|안\s?먹어요|안\s?먹고|그런\s?거\s?없)")
CORRECTION_RE = re.compile(r"(아[,.]?\s?아니(다|야|에요|요|지)|아니\s?아니|잘못\s?말|다시\s?말(할|씀)|정정|아니\s?그게\s?아니라|아참|아\s?맞다)")
FILLER_RE = re.compile(r"^(음+|어+|아+|그+|저기요?|그러니까|그게|뭐냐면|있잖아요)[,.\s]+")
ADHERENCE_RE = re.compile(r"(그대로|잘\s?(먹|챙겨|복용)|꾸준히|빠짐없이|매일.{0,8}먹|전처럼.{0,4}먹|빼먹지\s?않|먹고\s?있|챙겨\s?먹|네[,.\s]|^네$|예[,.\s])")
MISSED_RE = re.compile(r"(빠뜨|빼먹|깜빡|가끔.{0,4}안\s?먹|거르|걸러)")
STOPPED_RE = re.compile(r"(끊었|안\s?먹(어|고)|중단|그만\s?먹|바꿨|바꾸)")

GUARDIAN_RE = re.compile(r"(딸인데|아들인데|며느리|보호자|남편인데|아내인데|제가\s?(딸|아들|엄마|아빠))")


def clean(text: str) -> str:
    t = text.strip()
    for _ in range(3):
        t2 = FILLER_RE.sub("", t)
        if t2 == t:
            break
        t = t2
    return t.strip()


def classify_answer(text: str, slot: str | None = None) -> str:
    """'answered' | 'unknown' | 'declined' | 'none'."""
    t = clean(text)
    if DECLINE_RE.search(t):
        return "declined"
    if UNKNOWN_RE.search(t):
        # "콧물이 조금 나요. 쌕쌕 소리는 잘 모르겠어요." 처럼 아는 내용이 따로 있으면 응답함
        # 단, 약·알레르기는 하나라도 모르면 '모름'(확인이 필요한 정보이므로)
        parts = [x for x in re.split(r"[.?!]\s*", t) if len(x.strip()) > 3]
        if slot in ("medication", "allergy") or not parts or UNKNOWN_RE.search(parts[0]):
            return "unknown"
        if not any(not UNKNOWN_RE.search(x) and not DECLINE_RE.search(x) for x in parts):
            return "unknown"
    if NONE_RE.search(t) and len(re.sub(r"[\s,.!?~]", "", t)) <= 14:
        return "none"
    return "answered"


def split_correction(text: str) -> tuple[bool, str]:
    """'3일 전, 아 아니다, 그저께부터요' → (True, '그저께부터요')."""
    m = None
    for m in CORRECTION_RE.finditer(text):
        pass
    if not m:
        return False, text
    after = text[m.end():].strip(" ,.!~")
    return True, after or text


# ---------------- 첫 진술에서 뽑을 수 있는 정보 ----------------
SYMPTOM_WORDS = [
    "어지러", "어질", "핑", "아프", "아파", "아픈", "통증", "쑤시", "쑤셔", "결리", "저리", "저려",
    "기침", "가래", "콧물", "코막", "열이", "열나", "오한", "두통", "편두통", "메스꺼", "울렁",
    "구역", "토하", "토했", "설사", "변비", "소화가 안", "체한", "속쓰", "쓰려", "따끔", "가려",
    "두드러기", "부었", "붓", "부어", "숨", "두근", "피곤", "기운이 없", "잠을 못", "불면", "땀",
    "따가", "쓰라", "시려", "결려", "뻐근", "뻣뻣", "떨려", "떨림", "침침", "흐릿", "소변", "오줌",
    "피가", "멍", "상처", "답답", "몸살", "목이 아", "목이 칼칼", "칼칼", "이상해", "안 좋", "올라와", "접질", "삐었", "다쳤",
    "넘어졌", "빨갛", "빨개", "눈곱", "감기", "불안", "가렵", "가려워", "쓰러", "콕콕", "욱신", "시큰", "화끈", "체했", "더부룩",
]
NO_SYMPTOM_RE = re.compile(
    r"(별다른\s?(증상|건|거|이상|불편)|특별히\s?(아픈|불편한|이상한)\s?(데|곳|건)|"
    r"아픈\s?(데|곳)\s?(는|은)?\s?없|불편한\s?(데|곳)\s?(는|은)?\s?없|괜찮아요|똑같아요|그대로예요|"
    r"약만\s?(받으러|타러)|약\s?타러|처방만)"
)

BODY = [
    "머리", "이마", "관자놀이", "눈", "귀", "코", "목", "어깨", "가슴", "명치", "윗배", "아랫배", "배",
    "옆구리", "허리", "등", "엉덩이", "팔꿈치", "팔", "손목", "손가락", "손", "무릎", "발목", "엄지발가락", "새끼발가락", "발가락", "발뒤꿈치", "뒤꿈치", "골반", "사타구니", "턱", "뒷목", "정수리", "콧속", "편도",
    "발", "다리", "허벅지", "종아리", "피부", "속", "관절", "목구멍", "잇몸", "이빨", "치아", "얼굴",
]
SIDE = r"(오른쪽|왼쪽|양쪽|오른|왼|양)\s?"
BODY_RE = re.compile(r"(?<![가-힣])(" + SIDE + r")?(" + "|".join(sorted(BODY, key=len, reverse=True)) + r")(?=[이가은는을를도랑하쪽\s,.]|$)")

NUM_KO = r"(\d+~\d+|\d+|한|두|세|네|석|넉|다섯|여섯|일곱|여덟|아홉|열|며칠|몇|이틀|사흘|나흘|닷새|엿새|열흘|일주일|보름|반년)"
ONSET_RE = re.compile(
    NUM_KO + r"\s?(일|주|주일|달|개월|년|시간)\s?(전|째|됐|정도|쯤|가량|넘|이상|동안|부터)?[^\s,.]*"
    r"|(이틀|사흘|나흘|닷새|엿새|열흘|보름|일주일|반년)\s?(전|째|됐|정도|쯤|넘|동안|부터|가)[^\s,.]*"
    r"|(어제|그저께|그제|엊그제|오늘|지난주|지난달|작년|올해|며칠\s?전|이번\s?주|아까|새벽|어젯밤)[^\s,.]*"
)
SEVERITY_RE = re.compile(r"(\d+)\s?(점|쯤|정도)?\s?(점|/\s?10)|10\s?점\s?(중|만점에)\s?(\d+)")


CHANGE_RE = re.compile(r"(바꿨|바꾸었|바뀌었|새로|시작했|추가|끊었|사\s?먹|처방받|늘렸|줄였|붙이고|먹었어요|먹고\s?있어요|드시기\s?시작)")
PAIRED = ("무릎", "발", "손", "팔", "다리", "눈", "귀", "발목", "손목", "어깨", "엄지발가락", "발가락", "손가락", "옆구리", "허벅지", "종아리", "팔꿈치", "발바닥")


def med_changed(text: str) -> bool:
    """약 변경 답이 '변경 있음'인가. '약 바꾼 거 없어요'는 변경 없음."""
    t = clean(text)
    if classify_answer(t) != "answered":
        return False
    if NONE_RE.search(t) and not re.search(r"(새로|사\s?먹|끊었|붙이고|처방받|늘렸|줄였)", t):
        return False
    return bool(CHANGE_RE.search(t)) or not NONE_RE.search(t)


def has_symptom(text: str) -> bool:
    t = text
    for w in SYMPTOM_WORDS:
        for m in re.finditer(re.escape(w), t):
            tail = t[m.end(): m.end() + 8]
            head = t[max(0, m.start() - 4): m.start()]
            if re.match(r"^[^,.]{0,4}(지는|진\s?않|지\s?않|진\s?없|는\s?없|은\s?없|건\s?없|데는\s?없|곳은\s?없|데\s?없|거\s?없|지\s?도\s?않)", tail):
                continue
            if "안 " in head and len(head) <= 4:
                continue
            return True
    return False


def is_routine_opening(text: str) -> bool:
    return bool(NO_SYMPTOM_RE.search(text)) and not has_symptom(NO_SYMPTOM_RE.sub(" ", text))


def find_onset(text: str) -> str | None:
    m = ONSET_RE.search(re.sub(r"임신\s?\d+\s?주", "", text))
    if not m:
        return None
    return m.group(0).strip(" ,.")


def find_site(text: str) -> str | None:
    hits = []
    for m in BODY_RE.finditer(text):
        hits.append(m.group(0).strip())
    if not hits:
        return None
    # 중복 제거, 순서 유지
    seen = []
    for h in hits:
        if h not in seen:
            seen.append(h)
    return ", ".join(seen[:3])


def find_severity(text: str) -> str | None:
    m = SEVERITY_RE.search(text)
    return m.group(0).strip() if m else None


def mentioned_drugs(text: str, drugs: list[str]) -> list[str]:
    return [d for d in drugs if d and d in text]
