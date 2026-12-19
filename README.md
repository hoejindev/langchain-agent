# 어르신 폰 지킴이 (Senior Phone Guard)

2026 LangChain Personal Agent Hackathon 출품작.

어르신 휴대폰에 문자가 오면 **자녀 대신 판단해 주는 Deep Agent**다. 주문 내역, 거래 은행, 가족 연락처, 달력, 지원금 자격 같은 생활 정보와 대조해 판단하고, 어르신께는 큰 글씨로 다음 행동을 안내하며, 자녀에게는 꼭 필요할 때만 알린다.

## 제출 자료

**팀명** mcea. 대회 제출물(10쪽 설명서, 핵심 실행 기록, Deep Agents 범위·한계 등)은 [`submissions/langchain-personal-agent-2026/`](submissions/langchain-personal-agent-2026/README.md)에 모아 두었다. 키 없이 바로 돌려 보려면 `python -m guard.replay --model scripted`를 쓴다.

## 핵심 동작

| 판단 | 언제 | 하는 일 |
|---|---|---|
| 안내 | 진짜 문자인데 할 일이 있음 | 쉬운 말 안내 카드 (지원금 신청, 사진 보내는 법 등) |
| 경고 | 사기 문자 | 경고 카드 + 원문 **즉시 격리**, 자녀 알림은 승인 후 |
| 가족 확인 | 가족 이름인데 등록되지 않은 번호 | 승인 후 진짜 가족 번호로 확인 |
| 정정 | 기존 일정이 바뀜 | 변경 전후 카드, 승인 후 달력 수정 |
| 보류 | 위험하지만 급하지 않음 | 자녀 알림을 저녁 요약으로 미룸 |
| 침묵 | 중복, 이미 해결됨, 자격 없음, 일상 문자 | 아무것도 하지 않고 이유만 기록 |

원칙: **위험을 줄이는 행동(격리)은 즉시, 위험을 늘리는 행동(복원, 자녀 알림, 달력 변경 등)은 승인 후.** 모든 결정은 결정 로그와 LangSmith trace에 남긴다.

## 실행 방법

Python 3.12에서 개발하고 확인했다. 아래는 macOS·Linux 기준이고, Windows는 [바로 아래 절](#windows에서-실행)을 따른다.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # GOOGLE_API_KEY(필수), LANGSMITH_API_KEY(선택)를 채운다
```

```bash
python -m guard.replay --profile base          # 시나리오 18건 재생
python score.py runs/latest                    # 정답지와 비교
python -m guard.records runs/latest            # 제출용 핵심 실행 기록 → records/<run_id>/ (notify_all이면 개인화 사례만)
```

- 결과는 `runs/<시각>-<프로필>/`에 남는다. `cards.html`을 브라우저로 열면 들어온 문자, 어머님 화면의 카드, 처리 기록이 한 줄씩 보인다.
- `--profile notify_all`: 개인화 변형 (자녀가 medium 위험도 즉시 알림을 원할 때)
- `--events E01,E02,E03`: 일부 이벤트만 재생
- `--model scripted`: API 키 없이 미리 적은 대본으로 재생한다. 배관과 화면 확인용이고, 실제 판단 결과는 `records/`에 있다
- `--interactive`: 승인 요청을 `approvals.json` 대신 터미널에서 직접 답한다 (시연용)
- 모델은 `.env`의 `GUARD_MODEL`로 바꾼다 (기본 `google_genai:gemini-3.1-flash-lite`). 무료 등급 한도에 맞춰 `GUARD_RPM`으로 분당 호출 수를 제한한다.
- 키 없이 배관만 확인하려면 `pytest`를 실행한다. 대본 모델로 18건을 돌려 도구, 승인 중단·재개, 관문, 채점이 맞물리는지 본다.
- ROS처럼 `PYTHONPATH`를 바꿔 두는 환경에서는 다른 패키지가 섞여 `pytest`가 실패할 수 있다. 명령 앞에 `PYTHONPATH=`를 붙여 비우고 실행한다 (예: `PYTHONPATH= python -m pytest -q`).

### Windows에서 실행

PowerShell 기준이다. [python.org](https://www.python.org/downloads/)에서 Python 3.12를 설치할 때 "Add python.exe to PATH"를 켠다.

```powershell
git clone https://github.com/hoejindev/langchain-agent.git
cd langchain-agent
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # 메모장으로 .env를 열어 GOOGLE_API_KEY(필수), LANGSMITH_API_KEY(선택)를 채운다
```

```powershell
python -m guard.replay --profile base
python score.py runs\latest
python -m guard.records runs\latest
start runs\latest\cards.html   # 링크가 없으면 runs 아래 가장 최근 폴더의 cards.html을 연다
```

- `Activate.ps1`이 "스크립트를 실행할 수 없습니다"로 막히면, 그 창에서만 허용하고 다시 실행한다: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`
- 명령 프롬프트(cmd)에서는 `.venv\Scripts\activate.bat`으로 가상 환경을 켠다.
- Windows는 개발자 모드가 아니면 심볼릭 링크를 만들 수 없다. 그때는 `runs\latest` 대신 `runs\LATEST` 파일에 마지막 실행 경로가 적히고, `score.py`와 `guard.records`는 `runs\latest`를 그대로 넘겨도 그 파일을 읽어 찾는다.
- 다른 옵션(`--profile`, `--events`, `--interactive`)과 `pytest`는 위와 같다. Windows에서는 `PYTHONPATH=`를 붙이지 않는다.

## 심사용 재현

전체 18건을 돌리지 않아도 핵심 장면을 묶음별로 다시 볼 수 있다. 앞 이벤트가 만든 사건을 뒤 이벤트가 이어받으므로 묶음 단위로 돌린다. 각 묶음은 그 이벤트만 넣어도 정답과 같게 처리되는지 테스트(`test_review_scenes_reproduce_alone`)로 확인했다.

| 장면 | 명령 | 기대 결과 | 심사 기준 |
|---|---|---|---|
| 행동 | `--events E01,E02,E03` | E02: 경고·high, 즉시 격리, 어르신 승인 뒤 아들에게 알림 · E03: 같은 사기 문자 재발송, 관문이 모델 없이 격리하고 침묵 | 판단 정확성, 작업 완수 |
| 가족 확인 | `--events E04,E05` | E04: 가족 확인·high, 격리, 진짜 민수 번호로 확인 문자 · E05: 민수의 답장이 사건에 연결돼 사건 종료 | 판단 정확성 |
| 정정·중복 | `--events E09,E10` | E09: 정정, 어르신 승인 뒤 달력 17일 10시 → 18일 14시 · E10: 같은 안내 재발송, 관문이 침묵 | 판단 정확성 |
| 보류 | `--events E06,E07` | E06: 경고·medium, 아들 정책대로 저녁 요약에 보류 · E07: 요약을 승인 뒤 전송 | 개인화 |
| 거절 | `--events E13,E18` | E13: 경고·high, 격리, 아들 알림은 어르신이 거절 · E18: 복원 요청을 아들이 거절, 격리 유지 | 통제·추적 |
| 개인화 | `--profile notify_all --events E06,E07,E16` | 아들이 medium도 즉시 알림을 원하면 E06·E16은 승인 뒤 즉시 알림, E07은 보류 항목이 없어 침묵 | 개인화 |

```bash
python -m guard.replay --profile base --events E09,E10   # 예: 정정·중복 장면
python score.py runs/latest                              # 돌린 이벤트만 채점
```

- 승인 응답은 `data/scenario/approvals.json`에 적힌 대로 자동으로 들어간다. `--interactive`를 붙이면 직접 승인·거절할 수 있다.
- 모델 호출은 전체 18건에 70~100번쯤 든다(관문이 처리하는 이벤트는 0번). 무료 등급은 모델당 하루 500번이라 묶음별 재현은 물론 전체 재생도 충분하다.
- 우리가 돌린 전체 결과는 `records/`에 있다. 이벤트마다 읽은 자료, 부른 도구, 승인자와 거절 사유, 카드, LangSmith run id를 적었다.

## 구조

```
이벤트 ─▶ 규칙 관문 ─(뻔한 건 여기서 침묵)─▶ 결정 로그
              │
              ▼
          Deep Agent (Gemini) ── 읽기 도구 9개 ──▶ 프로필, 연락처, 발신처 명부, 주문, 달력, 지원금, 이력, 사건
              │
              ├─ 즉시 실행: 카드 작성, 격리, 저녁 요약 보류
              └─ 승인 후 실행 (interrupt_on): 복원, 자녀 알림, 가족 확인, 달력 변경, 알림, 저녁 요약 발송
                    └─ 승인 처리기: 정책 검사 → 승인자 결정 → approvals.json 또는 터미널 → 응답 없으면 보류
              ▼
          안전망 (미확인 발신처의 위험 문자는 자동 격리) ─▶ 사건 저장소, 결정 로그, 카드 화면, LangSmith
```

| 파일 | 역할 |
|---|---|
| `guard/replay.py` | 재생기 (CLI). 이벤트를 차례로 넣고 결과 폴더를 만든다 |
| `guard/gate.py` | 규칙 관문. 격리된 사건의 복사본, 끝난 사건의 재발송, 보낼 것 없는 저녁 요약을 LLM 없이 처리 |
| `guard/agent.py` | `create_deep_agent` 구성, 승인 중단(interrupt) 처리 반복, 실패 시 보류 |
| `guard/prompts.py` | 시스템 프롬프트 (판단 기준, 일하는 순서, 카드 규칙) |
| `guard/tools_read.py` | 읽기 도구 9개. `check_link`는 링크에 접속하지 않고 규칙으로만 판단 |
| `guard/tools_act.py` | 행동 도구 9개. 외부 행동 6개는 승인 후에만 실행되고, 발송은 `outbox/`에 파일로만 남김 |
| `guard/approvals.py` | 승인 처리기. 자녀 알림 정책 검사, 복원 승인자(medium→어머님, high→민수) 결정 |
| `guard/store.py` | 자료 로딩, 사건 저장소, 문자함·격리함, 결정 로그, 안전망 |
| `guard/render.py` | `cards.html` (어머님 화면 카드) |
| `guard/records.py` | 제출용 핵심 실행 기록. 실행 폴더에서 사례 6건(행동·확인·정정·보류·승인 거절·침묵)을 뽑아 문서로 정리. 개인화 변형(notify_all)은 달라지는 E06·E07·E16만 |
| `guard/scripted.py` | 대본 모델과 대본. 테스트와 키 없는 재생(`--model scripted`)에 쓴다 |
| `score.py` | 채점기. 판단·위험도·자녀 알림·원문 처리·필수 자료·카드·요약·달력을 정답지와 비교 |

실행 폴더 안에는 `decisions.jsonl`(이벤트별 입력, 읽은 자료, 요청·승인·실행한 행동, 최종 판단, 이유), `cases.json`, `state.json`, `inbox/`, `quarantine/`, `cards/`, `outbox/`, `cards.html`, `score.md`가 생긴다.

## 폴더 구조

```
guard/                      에이전트 코드
tests/                      대본 모델로 하는 배관 테스트
submissions/                대회 제출 자료 (설명서 PDF, 제출물 안내)
score.py                    채점기
docs/
  architecture-design.pdf   구조 설계서 (구조도, 순서도, 시퀀스, 상태도, 도구, 데이터 모델, 역할 구분 부록)
  deep-agents-scope.md      Deep Agents가 수행한 단계, 기존 자산과 새로 구현한 범위, 알려진 한계
records/                    제출용 핵심 실행 기록 (records/README.md)
data/                       시나리오 데이터 (자세한 설명은 data/README.md)
  profiles/                 어르신·자녀 프로필, 개인화 변형
  context/                  읽기 도구가 조회하는 자료 (연락처, 발신처 명부, 주문, 달력, 지원금 등)
  scenario/                 이벤트 18건, 승인 응답, 정답지(expected.json)
```

모든 인물, 번호, 링크는 가상이며, 시나리오의 링크는 실제로 접속하지 않는다. 자녀 알림·가족 확인 등 외부 발송도 실제로 보내지 않고 `outbox/`에 파일로만 남긴다.

## 진행 상황

- [x] 기획, 시나리오 데이터, 정답지
- [x] 구조 설계 (`docs/architecture-design.pdf`)
- [x] 에이전트 구현 (`guard/`), 채점기 (`score.py`), 카드 화면 (`cards.html`), 배관 테스트
- [x] Gemini로 실제 재생, 프롬프트 다듬기 (기본 프로필 18/18, `gemini-3.1-flash-lite`)
- [x] 실행 기록 도구와 사례 선별 (`guard/records.py`), Deep Agents 범위·한계 문서
- [x] LangSmith 추적을 켠 실행 기록 6건 (`records/20261217-153635-base/`, 18/18)
- [x] 개인화 변형 실측 18/18, 달라진 3건 기록 (`records/20261217-162411-notify_all/`)
- [x] 설명서 10쪽 (`submissions/langchain-personal-agent-2026/description.pdf`)
- [x] 3분 영상
