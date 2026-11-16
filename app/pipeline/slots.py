"""문진 슬롯 정의와 상태 상수."""
from __future__ import annotations

# 슬롯 상태 5가지. '모름'은 절대 '없음'으로 바뀌지 않는다.
ANSWERED = "answered"        # 응답함
UNKNOWN = "unknown"          # 모름
DECLINED = "declined"        # 답하지 않음
INCONSISTENT = "inconsistent"  # 진술 불일치(문진 중 말을 바꿈)
NOT_ASKED = "not_asked"      # 아직 묻지 않음

STATUS_KO = {
    ANSWERED: "응답함",
    UNKNOWN: "모름",
    DECLINED: "답하지 않음",
    INCONSISTENT: "진술 불일치",
    NOT_ASKED: "아직 묻지 않음",
}

SLOT_KEYS = [
    "chief", "site", "onset", "character", "severity", "aggravating",
    "associated", "medication", "med_change", "allergy", "wish", "questions",
]

SYMPTOM_TRACK = [
    "site", "onset", "character", "severity", "aggravating", "associated",
    "medication", "med_change", "allergy", "wish", "questions",
]
ROUTINE_TRACK = ["medication", "med_change", "allergy", "wish", "questions"]

UNKNOWN_OPT = {"label": "잘 모르겠어요", "value": "잘 모르겠어요"}

SLOTS: dict[str, dict] = {
    "chief": {
        "label": "주 증상",
        "q": "오늘 어디가, 어떻게 불편해서 오셨어요?",
        "sub": "지난번과 달라진 점이 있으면 말씀해 주세요.",
        "options": [
            {"label": "지난번과 똑같아요", "value": "별다른 증상 없고 지난번과 똑같아요."},
            {"label": "약만 받으러 왔어요", "value": "별다른 증상 없고 약만 받으러 왔어요."},
            {"label": "새로 불편한 데가 있어요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "site": {
        "label": "부위",
        "q": "어디가 불편하세요?",
        "options": [
            {"label": "머리", "value": "머리"},
            {"label": "배", "value": "배"},
            {"label": "허리·다리", "value": "허리랑 다리"},
            {"label": "목·기침", "value": "목"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "onset": {
        "label": "발생 시기",
        "q": "언제부터 그러셨어요?",
        "options": [
            {"label": "오늘", "value": "오늘부터요"},
            {"label": "2~3일 전", "value": "2~3일 전부터요"},
            {"label": "1~2주 전", "value": "1~2주 전부터요"},
            {"label": "한 달 넘었어요", "value": "한 달 넘었어요"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "character": {
        "label": "양상",
        "q": "어떤 느낌이세요?",
        "options": [
            {"label": "콕콕 찌르듯", "value": "콕콕 찌르듯이 아파요"},
            {"label": "묵직하게", "value": "묵직하게 아파요"},
            {"label": "핑 도는 느낌", "value": "핑 도는 느낌이에요"},
            {"label": "욱신욱신", "value": "욱신욱신해요"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "severity": {
        "label": "정도",
        "q": "얼마나 불편하세요?",
        "options": [
            {"label": "참을 만해요", "value": "참을 만해요"},
            {"label": "일상생활이 힘들어요", "value": "일상생활이 힘들어요"},
            {"label": "너무 심해요", "value": "너무 심해요"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "aggravating": {
        "label": "악화·완화 요인",
        "q": "언제 더 심해지거나 나아지세요?",
        "options": [
            {"label": "움직일 때", "value": "움직일 때 심해져요"},
            {"label": "아침에", "value": "아침에 심해요"},
            {"label": "밤에", "value": "밤에 심해요"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "associated": {
        "label": "동반 증상",
        "q": "같이 나타나는 다른 증상이 있으세요?",
        "options": [
            {"label": "없어요", "value": "없어요"},
            {"label": "열이 나요", "value": "열이 나요"},
            {"label": "속이 메스꺼워요", "value": "속이 메스꺼워요"},
            {"label": "말로 할게요", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "medication": {
        "label": "복용 약",
        "q": "지금 드시는 약은 어떻게 드시고 계세요?",
        "q_prior": "지난번에 받은 약을 그대로 드시고 계세요?",
        "options": [
            {"label": "네, 그대로 먹어요", "value": "네, 그대로 잘 먹고 있어요"},
            {"label": "가끔 빠뜨려요", "value": "가끔 빠뜨려요"},
            {"label": "끊었거나 바꿨어요", "speak": True},
            UNKNOWN_OPT,
        ],
        "options_first": [
            {"label": "먹는 약 없어요", "value": "먹는 약 없어요"},
            {"label": "있어요 (말로 할게요)", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "med_change": {
        "label": "약 변경",
        "q": "최근에 약을 바꾸거나, 새로 드시기 시작한 약이 있나요?",
        "options": [
            {"label": "없어요", "value": "없어요"},
            {"label": "있어요 (말로 할게요)", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "allergy": {
        "label": "약 알레르기",
        "q": "약을 먹고 두드러기나 부작용이 난 적이 있으세요?",
        "options": [
            {"label": "없어요", "value": "없어요"},
            {"label": "있어요 (말로 할게요)", "speak": True},
            UNKNOWN_OPT,
        ],
    },
    "wish": {
        "label": "꼭 전하고 싶은 말",
        "q": "의사 선생님께 꼭 전하고 싶은 말이 있으세요?",
        "options": [
            {"label": "없어요", "value": "없어요"},
            {"label": "있어요 (말로 할게요)", "speak": True},
        ],
    },
    "questions": {
        "label": "궁금한 점",
        "q": "선생님께 여쭤보고 싶은 게 있으세요?",
        "options": [
            {"label": "없어요", "value": "없어요"},
            {"label": "있어요 (말로 할게요)", "speak": True},
        ],
    },
}


def empty_slots() -> dict[str, dict]:
    return {
        k: {"status": NOT_ASKED, "value": None, "evidence": [], "history": [], "source": None}
        for k in SLOT_KEYS
    }
