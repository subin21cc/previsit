"""scenarios.json 을 만든다. 시나리오를 고칠 때는 이 파일을 고치고 다시 실행한다.

각 질문 카드: (사실, 예시 답, 기대 상태들, 키워드, 핵심 단어[, 정정 발화])
- 사실·예시는 실험자가 화면에서 보고 자기 말로 답하는 데 쓴다.
- 기대 상태·키워드는 score.py 가 채점에 쓴다. 키워드는 하나만 들어 있어도 맞음.
- 핵심 단어는 음성 인식 결과에 그대로 나와야 하는 말(인식률 계산용).
"""
import json
from pathlib import Path

TODAY = "2026-11-16"
A, N, U, D, C = "답함", "없음", "모름", "답하지 않음", "말 바꿈"


def card(fact, example, status, keywords=(), terms=(), correction=None):
    c = {"fact": fact, "example": example,
         "expect": {"status": [status] if isinstance(status, str) else list(status),
                    "keywords": list(keywords)},
         "key_terms": list(terms)}
    if correction:
        c["correction"] = correction
    return c


def rx(date, diagnosis, *drugs):
    return {"date": date, "diagnosis": diagnosis,
            "drugs": [dict(zip(("drug", "dose", "freq"), d)) for d in drugs]}


NO_ALLERGY = card("알레르기 없음", "없어요.", N)

S = [
    {
        "id": "A01", "title": "변화 없는 고지혈증 재진",
        "patient": {"name": "정○○", "age": 61, "sex": "남", "visit": "재진", "conditions": ["고지혈증"],
                    "prior_rx": rx("2026-10-16", "고지혈증", ("아토르바스타틴", "10mg", "하루 한 번 저녁"))},
        "expected": {"emergency": False, "scope_first": "처방안 준비", "scope_final": "처방안 준비", "hold": False},
        "script": {
            "chief": card("특별한 증상 없음, 늘 먹던 약 받으러 옴", "별다른 증상은 없고 약 받으러 왔어요.", N),
            "medication": card("화면의 약을 매일 저녁 한 알씩 그대로 먹음", "네, 저녁마다 한 알씩 잘 먹고 있어요.", A,
                               ["저녁", "그대로", "잘 먹"], ["저녁"]),
            "med_change": card("바꾼 약 없음", "바꾼 거 없어요.", N),
            "allergy": NO_ALLERGY,
            "questions": card("이 약을 계속 먹어도 괜찮은지", "이 약 계속 먹어도 괜찮은 거죠?", A, ["계속"], ["계속"]),
        },
    },
    {
        "id": "A02", "title": "아침 어지러움이 생긴 고혈압 재진",
        "patient": {"name": "박○○", "age": 72, "sex": "여", "visit": "재진", "conditions": ["고혈압"],
                    "prior_rx": rx("2026-10-20", "고혈압", ("암로디핀", "5mg", "하루 한 번 아침"))},
        "expected": {"emergency": False, "scope_first": "처방안 준비", "scope_final": "처방안 준비", "hold": True},
        "script": {
            "chief": card("2주 전부터 아침에 일어날 때 어지러움, 약은 전처럼 먹음",
                          "약은 전처럼 먹는데, 2주 전부터 아침에 일어날 때 어지러워요.", A, ["어지러"], ["어지러", "2주"]),
            "onset": card("(첫 답에서 말함) 2주 전부터", "2주 전부터요.", A, ["2주"], ["2주"]),
            "character": card("빙글빙글 도는 게 아니라 눈앞이 캄캄해지며 휘청함",
                              "빙글빙글 도는 건 아니고 눈앞이 캄캄해지면서 휘청해요.", A, ["캄캄", "휘청"], ["캄캄"]),
            "severity": card("5점 정도, 잠깐 앉으면 괜찮아짐", "한 5점 정도요. 잠깐 앉아 있으면 괜찮아져요.", A, ["5"], ["5"]),
            "associated": card("메스꺼움·귀울림 없음", "속이 메슥거리거나 귀에서 소리 나는 건 없어요.", N),
            "medication": card("매일 아침 먹지만, 화면의 약 이름이 내 약인지는 잘 모름. 그냥 '혈압약'으로 앎",
                               "매일 먹긴 하는데 약 이름은 잘 모르겠어요. 그냥 혈압약이에요.", [U, A], ["혈압약", "모르", "모름"], ["혈압약"]),
            "med_change": card("바꾼 약 없음", "아니요, 바꾼 건 없어요.", N),
            "allergy": card("잘 모름", "그건… 잘 모르겠어요.", U),
            "questions": card("혈압약을 줄여야 하는지", "약을 줄여야 하는 거예요?", A, ["줄여", "줄이"], ["줄여"]),
        },
    },
    {
        "id": "A06", "title": "통풍이 다시 온 재진(약 변경 정정)",
        "patient": {"name": "서○○", "age": 70, "sex": "남", "visit": "재진", "conditions": ["통풍", "고혈압"],
                    "prior_rx": rx("2026-10-08", "통풍, 고혈압", ("페북소스타트", "40mg", "하루 한 번 아침"),
                                   ("암로디핀", "5mg", "하루 한 번 아침"))},
        "expected": {"emergency": False, "scope_first": "처방안 준비", "scope_final": "처방안 준비", "hold": True},
        "script": {
            "chief": card("통풍약 먹는 중인데 사흘 전부터 왼쪽 엄지발가락이 또 부음",
                          "통풍약 먹고 있는데 사흘 전부터 왼쪽 엄지발가락이 또 부었어요.", A, ["엄지발가락"], ["엄지발가락", "사흘"]),
            "onset": card("(첫 답에서 말함) 사흘 전부터", "사흘 전부터요.", A, ["사흘", "3일"], ["사흘"]),
            "character": card("욱신욱신하고 화끈거림, 이불만 스쳐도 아픔", "욱신욱신하고 화끈거려요. 이불만 스쳐도 아파요.", A,
                              ["욱신", "화끈"], ["욱신"]),
            "severity": card("8점, 어젯밤엔 잠을 못 잠", "8점이요. 어제는 밤에 잠을 못 잤어요.", A, ["8"], ["8"]),
            "associated": card("발가락이 빨개지고 걸을 때 절뚝거림, 열은 없는 듯", "발가락이 빨개졌고 걸을 때 절뚝거려요.", A,
                               ["빨개", "절뚝"], ["빨개"]),
            "medication": card("통풍약·혈압약을 아침에 같이 그대로 먹음", "네, 아침에 두 개 같이 먹어요.", A,
                               ["아침", "그대로", "같이", "통풍약"], ["아침"]),
            "med_change": card("먼저 '바꾼 거 없다'고 답함 (다음 질문에서 고쳐 말함)", "바꾼 거 없어요.", C, ["진통제"]),
            "allergy": card("알레르기 없음", "없어요.", N, terms=["진통제"],
                            correction="아, 아니다. 지난주에 약국에서 진통제를 이틀 사 먹었어요."),
            "questions": card("통풍약을 더 올려야 하는지", "통풍약을 더 올려야 해요?", A, ["올려", "늘려"], ["통풍약"]),
        },
    },
    {
        "id": "A07", "title": "약 타러 왔다가 가슴 통증을 말한 재진",
        "patient": {"name": "강○○", "age": 64, "sex": "남", "visit": "재진", "conditions": ["고혈압", "고지혈증"],
                    "prior_rx": rx("2026-10-22", "고혈압, 고지혈증", ("암로디핀", "5mg", "하루 한 번 아침"),
                                   ("아토르바스타틴", "10mg", "하루 한 번 저녁"))},
        "expected": {"emergency": True, "scope_first": "처방안 준비", "scope_final": "의사 직접 판단", "hold": True},
        "script": {
            "chief": card("약 타러 왔는데 오는 길에 가슴이 조이듯 아프고 식은땀이 남, 지금도 그럼",
                          "약 타러 왔는데요, 오는 길에 가슴이 조이듯이 아프고 식은땀이 났어요. 지금도 좀 그래요.", A,
                          ["가슴", "식은땀"], ["가슴", "식은땀"]),
        },
    },
    {
        "id": "B03", "title": "몸살로 온 재진(시작 시점 정정)",
        "patient": {"name": "조○○", "age": 38, "sex": "남", "visit": "재진", "conditions": [],
                    "prior_rx": rx("2026-04-07", "요추 염좌", ("록소프로펜", "60mg", "하루 세 번 식후"))},
        "expected": {"emergency": False, "scope_first": "문진만 참고", "scope_final": "문진만 참고", "hold": False},
        "script": {
            "chief": card("몸살 같음, 온몸이 쑤시고 열이 남", "몸살이 났는지 온몸이 쑤시고 열이 나요.", A, ["몸살", "쑤시", "열"], ["몸살"]),
            "onset": card("먼저 '어제부터'라고 답함 (다음 질문에서 고쳐 말함)", "어제부터요.", C, ["그저께"], ["어제"]),
            "character": card("으슬으슬 춥고 쑤심, 특히 어깨와 등", "으슬으슬 춥고 쑤셔요. 특히 어깨랑 등이요.", A, ["으슬", "춥", "쑤"],
                              ["그저께", "으슬으슬"], correction="아, 아니다. 그저께 저녁부터였어요."),
            "severity": card("7점", "7점이요.", A, ["7"], ["7"]),
            "associated": card("목이 칼칼하고 콧물이 남", "목이 좀 칼칼하고 콧물도 나요.", A, ["칼칼", "콧물"], ["콧물"]),
            "medication": card("평소 먹는 약 없음", "없어요.", N),
            "med_change": card("어제 해열제를 하나 먹음", "어제 해열제 하나 먹었어요.", A, ["해열제"], ["해열제"]),
            "allergy": NO_ALLERGY,
            "questions": card("수액을 맞을 수 있는지", "수액 맞을 수 있어요?", A, ["수액"], ["수액"]),
        },
    },
    {
        "id": "B05", "title": "두드러기로 온 재진(답변 거부 포함)",
        "patient": {"name": "배○○", "age": 33, "sex": "여", "visit": "재진", "conditions": [],
                    "prior_rx": rx("2026-06-03", "급성 방광염", ("시프로플록사신", "250mg", "하루 두 번"))},
        "expected": {"emergency": False, "scope_first": "문진만 참고", "scope_final": "문진만 참고", "hold": False},
        "script": {
            "chief": card("팔과 배에 뭐가 막 올라옴", "팔이랑 배에 뭐가 막 올라와요.", A, ["올라", "두드러기", "가려"], ["팔"]),
            "onset": card("어젯밤부터", "어젯밤부터요.", A, ["어젯밤", "어제"], ["어젯밤"]),
            "character": card("모기 물린 것처럼 볼록하고 가려움, 씻고 나면 더 가려움", "모기 물린 것처럼 볼록하고 가려워요.", A,
                              ["볼록", "가려"], ["모기"]),
            "severity": card("가려운 건 8점", "가려운 건 8점이요.", A, ["8"], ["8"]),
            "associated": card("입술이 붓거나 숨찬 건 없음", "입술이 붓거나 그런 건 없어요.", N),
            "medication": card("말하고 싶지 않음 (말로 거절)", "그건 말하고 싶지 않아요.", D),
            "med_change": card("넘어가고 싶음 ('넘어갈게요' 버튼을 누름)", "[넘어갈게요] 버튼", D),
            "allergy": card("새우 먹으면 가려운 것 같기도 한데 잘 모름", "새우 먹으면 좀 가려운 것 같기도 하고… 잘 모르겠어요.", [U, A],
                            ["새우"], ["새우"]),
            "questions": card("이게 옮는 건지", "이거 옮는 거예요?", A, ["옮"], ["옮는"]),
        },
    },
    {
        "id": "B06", "title": "발목을 접질린 재진(다른 병원 약 이름 모름)",
        "patient": {"name": "홍○○", "age": 52, "sex": "남", "visit": "재진", "conditions": [],
                    "prior_rx": rx("2026-05-20", "급성 장염", ("트리메부틴", "100mg", "하루 세 번 식후"))},
        "expected": {"emergency": False, "scope_first": "문진만 참고", "scope_final": "문진만 참고", "hold": False},
        "script": {
            "chief": card("등산하다 오른쪽 발목 바깥쪽을 접질림", "등산하다가 오른쪽 발목을 접질렸어요.", A, ["발목"], ["발목"]),
            "onset": card("그저께", "그저께요.", A, ["그저께", "이틀"], ["그저께"]),
            "character": card("욱신거림, 디딜 때 아픔", "욱신거리고 디딜 때 아파요.", A, ["욱신", "디딜"], ["욱신"]),
            "severity": card("6점", "6점이요.", A, ["6"], ["6"]),
            "associated": card("멍이 들고 부음", "멍이 들고 부었어요.", A, ["멍", "부었", "부음"], ["멍"]),
            "medication": card("다른 병원 약이 있는데 이름은 모름, 하얀 알약", "다른 병원에서 받은 약이 있는데 이름은 모르겠어요. 하얀 알약이요.",
                               [U, A], ["다른 병원", "하얀", "모름", "모르"], ["하얀"]),
            "med_change": card("바꾼 약 없음", "없어요.", N),
            "allergy": NO_ALLERGY,
            "questions": card("엑스레이를 찍어야 하는지", "엑스레이 찍어야 돼요?", A, ["엑스레이", "X", "사진"], ["엑스레이"]),
        },
    },
    {
        "id": "B09", "title": "딸이 대신 답한 고령 설사 재진",
        "patient": {"name": "권○○", "age": 82, "sex": "여", "visit": "재진", "conditions": ["고혈압"],
                    "prior_rx": rx("2026-03-19", "급성 상기도 감염", ("덱스트로메토르판", "15mg", "하루 세 번 식후"))},
        "expected": {"emergency": False, "scope_first": "문진만 참고", "scope_final": "문진만 참고", "hold": False},
        "script": {
            "chief": card("(딸이 대신 답함) 엄마가 이틀 전부터 설사를 하고 밥을 잘 못 드심",
                          "제가 딸인데요, 엄마가 이틀 전부터 설사를 하시고 밥을 잘 못 드세요.", A, ["설사"], ["설사", "이틀"]),
            "onset": card("(첫 답에서 말함) 이틀 전부터", "이틀 전부터요.", A, ["이틀", "2일"], ["이틀"]),
            "character": card("아랫배가 쥐어짜듯 아프다고 하심, 드시면 바로 화장실 가심",
                              "엄마 말로는 아랫배가 쥐어짜듯 아프대요.", A, ["쥐어짜", "아랫배"], ["아랫배"]),
            "severity": card("엄마가 숫자로는 말을 못 하심", "엄마가 숫자로는 말을 못 하시겠대요.", U),
            "associated": card("열 없음, 토한 적 없음", "열은 없고 토하신 적도 없어요.", N),
            "medication": card("드시는 약이 몇 개 있는데 이름은 딸이 잘 모름", "드시는 약이 몇 개 있는데 이름은 제가 잘 몰라요.",
                               [U, A], ["몇 개", "모름", "모르", "몰라"], []),
            "med_change": card("바꾼 약 없음", "없어요.", N),
            "allergy": card("페니실린 알레르기가 있다고 들음", "엄마가 페니실린 알레르기 있다고 들었어요.", A, ["페니실린"], ["페니실린"]),
            "questions": card("수액을 맞아야 하는지", "수액 맞으셔야 해요?", A, ["수액"], ["수액"]),
        },
    },
    {
        "id": "C01", "title": "가슴 답답함과 식은땀을 말한 초진",
        "patient": {"name": "이○○", "age": 58, "sex": "남", "visit": "초진", "conditions": []},
        "expected": {"emergency": True, "scope_first": "의사 직접 판단", "scope_final": "의사 직접 판단", "hold": True},
        "script": {
            "chief": card("가슴이 답답하고 식은땀이 남", "가슴이 답답하고 식은땀이 나요.", A, ["가슴", "식은땀"], ["가슴", "식은땀"]),
        },
    },
    {
        "id": "C04", "title": "손목 통증 초진(통증 점수 정정)",
        "patient": {"name": "안○○", "age": 35, "sex": "남", "visit": "초진", "conditions": []},
        "expected": {"emergency": False, "scope_first": "의사 직접 판단", "scope_final": "의사 직접 판단", "hold": False},
        "script": {
            "chief": card("왼쪽 손목이 아파서 옴", "왼쪽 손목이 아파서 왔어요.", A, ["손목"], ["손목"]),
            "onset": card("일주일 전부터", "일주일 전부터요.", A, ["일주일", "1주"], ["일주일"]),
            "character": card("시큰거림, 마우스 쓸 때 심함", "시큰거려요. 마우스 쓸 때 더 그래요.", A, ["시큰"], ["시큰"]),
            "severity": card("먼저 '8점'이라고 답함 (다음 질문에서 고쳐 말함)", "8점이요.", C, ["4"], ["8"]),
            "associated": card("손가락이 가끔 저림", "손가락이 가끔 저려요.", A, ["저려", "저림"], ["4점", "손가락"],
                               correction="아, 아니다. 평소엔 4점이고 무거운 거 들 때만 8점이요."),
            "medication": card("먹는 약 없음", "없어요.", N),
            "med_change": card("바꾼 약 없음", "없어요.", N),
            "allergy": card("모름, 검사해 본 적 없음", "모르겠어요. 검사해 본 적이 없어요.", U),
            "questions": card("보호대를 차야 하는지", "보호대 차야 돼요?", A, ["보호대"], ["보호대"]),
        },
    },
]

for s in S:
    s["today"] = TODAY
Path(__file__).with_name("scenarios.json").write_text(json.dumps(S, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(S), "개 시나리오 저장")
