# 피클 연결의 작동 원리

pickle-relay는 피클 앱이 쓰는 서버에 휴대폰 앱과 같은 방식으로 접속합니다. 피클에는 공개 API가 없기 때문입니다. 로그인은 카카오 계정(또는 문자 인증)으로 하고, 받은 세션 토큰은 이 컴퓨터의 `~/.pickle-relay/session.json`에 저장합니다. 명령은 피클 대화방에 일반 채팅 메시지로 보내고, 답은 대화방의 새 메시지를 3초마다 조회해서 받습니다. 피클 서버는 "일이 끝났다"는 신호를 따로 보내지 않으므로, 끝났는지는 pickle-relay가 메시지 내용과 조용한 시간으로 판정합니다.

이 문서의 설명은 이 저장소의 코드(커밋 `95f8281` 기준)를 근거로 합니다. 코드가 아니라 [skills/pickle-relay/references/protocol.md](../skills/pickle-relay/references/protocol.md)에 적힌 관찰을 근거로 한 문장은 그렇다고 표시했습니다.

## 목차

- [전체 흐름](#전체-흐름)
- [구성 요소](#구성-요소)
- [1. 앱처럼 접속하기](#1-앱처럼-접속하기)
- [2. 로그인](#2-로그인)
- [3. 토큰과 갱신](#3-토큰과-갱신)
- [4. 보내기](#4-보내기)
- [5. 받기와 원장](#5-받기와-원장)
- [6. 끝났는지 판정하기](#6-끝났는지-판정하기)
- [7. 옆 패널](#7-옆-패널)
- [8. 승인 카드와 사람 확인](#8-승인-카드와-사람-확인)
- [보안: 무엇을 저장하고 누가 읽을 수 있는가](#보안-무엇을-저장하고-누가-읽을-수-있는가)
- [문제 해결](#문제-해결)
- [실제 실행 기록](#실제-실행-기록)

## 전체 흐름

아래 그림은 로그인, 보내기, 답 받기를 한 번씩 거치는 순서입니다. 번호는 실제로 일어나는 순서입니다.

```mermaid
sequenceDiagram
    autonumber
    actor U as 사용자
    participant CC as Claude Code
    participant CLI as bin/pickle-relay
    participant BR as 브라우저
    participant K as 카카오 인증 서버
    participant H as PickleRelayKakaoLogin 앱
    participant PS as 피클 서버
    participant PN as 옆 패널

    Note over U,PS: 로그인 (pickle-relay login)
    U->>CC: /pickle-relay login
    CC->>CLI: pickle-relay login
    CLI->>CLI: PKCE verifier를 만들어 pending.json에 저장
    CLI->>H: 핸들러 앱을 만들고 kakao 스킴에 등록
    CLI->>BR: 카카오 로그인 주소를 연다
    U->>BR: 카카오 로그인 후 앱 열기를 허용
    BR->>K: 인가 요청 (code_challenge 포함)
    K-->>BR: kakao앱키://oauth?code=... 주소로 이동
    BR->>H: 사용자 정의 스킴 주소를 넘긴다
    H->>H: 주소를 kakao-redirect.txt에 기록
    loop 최대 240초, 1초마다
        CLI->>CLI: kakao-redirect.txt가 생겼는지 확인
    end
    CLI->>K: POST /oauth/token (code, code_verifier)
    K-->>CLI: id_token
    CLI->>PS: POST /api/login-sessions (provider kakao, id_token)
    PS-->>CLI: login_session_token, login_session_jwt
    CLI->>CLI: session.json에 저장 (권한 0600)
    CLI-->>CC: 한 줄 JSON (logged_in true)

    Note over U,PS: 보내기 (pickle-relay ask)
    U->>CC: 피클한테 일을 시킨다
    CC->>CLI: pickle-relay ask "명령문" --wait 600
    opt JWT 만료 60초 전부터
        CLI->>PS: POST /api/login-sessions/refresh
        PS-->>CLI: 새 JWT와 새 login_session_token
    end
    CLI->>PS: GET history/delta (승인 카드 확인)
    PS-->>CLI: 새 메시지와 카드 상태
    CLI->>PS: POST /api/rooms/방/messages (text, client_msg_id)
    PS-->>CLI: status ok, seq null
    CLI->>CLI: ledger.jsonl에 보낸 글 기록

    Note over U,PS: 답 받기 (wait)
    loop 판정이 날 때까지 3초마다
        CLI->>PS: GET /api/rooms/방/history/delta?after_seq=N
        PS-->>CLI: items, next_after, card_states
        CLI->>CLI: 새 메시지는 ledger.jsonl, 커서와 카드 상태는 cursor.json
    end
    CLI-->>CC: 한 줄 JSON (status, replies)
    CC-->>U: 답을 정리해서 보여 준다

    loop 패널이 열려 있는 동안 4초마다
        PN->>CLI: pickle-relay poll
        CLI->>PS: GET history/delta
        CLI-->>PN: 최근 원장 120줄
    end
```

## 구성 요소

| 구성 요소 | 하는 일 |
|---|---|
| `skills/pickle-relay/SKILL.md` | Claude가 따르는 작업 지침입니다. 빠진 조건을 묻고, 명령문을 만들고, `ask`의 결과 상태별로 무엇을 할지 정합니다. |
| `commands/pickle-relay.md` | `/pickle-relay` 명령입니다. 인자에 따라 상태 확인, 로그인, 일 맡기기로 나눠 위 스킬을 따르게 합니다. |
| `bin/pickle-relay` | Claude와 패널이 부르는 명령줄 도구입니다. 모든 명령이 표준 출력에 JSON 한 줄을 냅니다. 승인 카드 확인 단계도 여기에 있습니다. |
| `bin/relay_core.py` | 대화방 찾기, 보내기, 새 메시지 받기, 원장 기록, 끝났는지 판정, 늦은 답 찾기를 맡습니다. |
| `bin/pickle_api.py` | 피클 서버와 카카오 인증 서버에 HTTP 요청을 보냅니다. 로그인, 토큰 갱신, 앱 헤더, 핸들러 앱 설치를 맡습니다. 외부 라이브러리 없이 파이썬 표준 라이브러리만 씁니다. 카카오 로그인의 스킴 처리에만 macOS의 pyobjc(AppKit)를 씁니다. |
| `hooks/register.tsx` | Claude Code 옆 패널입니다. 원장을 말풍선으로 그리고, 패널 입력창의 글을 보내고, 늦게 온 답을 Claude에게 알립니다. |
| `~/Applications/PickleRelayKakaoLogin.app` | 첫 카카오 로그인 때 `pickle_api.py`가 만드는 작은 AppleScript 앱입니다. 카카오가 돌려보내는 주소를 받아 파일로 넘깁니다. |
| `~/.pickle-relay/` | 세션, 원장, 커서, 기록 파일을 두는 폴더입니다. [보안](#보안-무엇을-저장하고-누가-읽을-수-있는가) 절에 파일별 내용을 적었습니다. |
| `tests/test_relay.py` | 루프백 주소의 가짜 피클 서버로 위 동작을 검사하는 시험입니다. 실제 피클 서버에는 접속하지 않습니다. |

## 1. 앱처럼 접속하기

`pickle_api.py`는 모든 요청을 `https://character-api-prod.picklemem.com`으로 보냅니다. 요청마다 피클 iOS 앱이 보내는 것과 같은 헤더를 붙입니다. `User-Agent`, `X-Client-Version`, `X-Client-Build`, `X-Client-Platform: ios`, `X-Pickle-*` 헤더들이 여기에 들어갑니다(`headers()` 함수). 이 헤더 값은 MIT 라이선스의 junhoyeo/openpickle이 정리한 iOS 프로필에서 왔습니다.

앱 버전과 빌드 번호의 기본값은 각각 `1.1.19`와 `202611071128`입니다. 환경 변수 `PICKLE_RELAY_APP_VERSION`과 `PICKLE_RELAY_APP_BUILD`로 바꿀 수 있습니다. protocol.md에는 이 헤더가 없거나 낡으면 서버 앞단(CloudFront)이 HTML로 된 403을 돌려준다는 관찰이 적혀 있습니다.

인증서 검증에는 `/etc/ssl/cert.pem`을 씁니다. 응답이 JSON이 아니면 앞 300자를 `{"_raw": ...}`로 돌려줍니다. 네트워크가 끊기면 예외를 던지지 않고 상태 코드 0과 `{"error": "network"}`를 돌려줍니다.

## 2. 로그인

### 카카오 로그인

피클에 카카오로 가입한 계정은 카카오 OAuth의 PKCE 방식으로 로그인합니다. 순서는 다음과 같습니다.

1. `cmd_kakao_start()`가 무작위 verifier를 만들고, 그 SHA-256 값을 challenge로 씁니다. verifier는 `~/.pickle-relay/pending.json`에 저장합니다.
2. `ensure_handler()`가 `~/Applications/PickleRelayKakaoLogin.app`을 만들고 macOS에 등록합니다. 이 앱은 `kakao<앱키>` 스킴의 주소를 받으면 그 주소를 `~/.pickle-relay/kakao-redirect.txt`에 씁니다. 화면에 창을 띄우지 않는 앱입니다(`LSBackgroundOnly`).
3. 그 스킴을 이미 다른 앱(예를 들어 맥용 피클 앱)이 맡고 있었다면, 로그인하는 동안만 이 앱으로 바꾸고 원래 앱의 경로를 `pending.json`에 적어 둡니다. 맡은 앱이 없었다면 바꾸는 단계 없이 등록만 합니다. 이 저장소를 처음 실제로 쓴 맥에는 맡은 앱이 없었고, 등록 뒤 이 앱이 스킴을 맡았습니다.
4. 카카오 로그인 주소를 `open` 명령으로 엽니다. 이 명령은 기본 브라우저를 씁니다. `--no-open`을 주면 열지 않고 주소만 표준 오류에 출력합니다.
5. 사용자가 로그인하면 카카오는 브라우저를 `kakao<앱키>://oauth?code=...` 주소로 보냅니다. 브라우저가 이 주소를 macOS에 넘기면, macOS가 2번의 앱을 실행하고 앱이 주소를 파일에 씁니다.
6. `_kakao_finish()`는 그 파일이 생기기를 1초마다 확인합니다. `pickle-relay login`은 240초까지 기다립니다.
7. 파일에서 `code`를 꺼내, verifier와 함께 `https://kauth.kakao.com/oauth/token`에 보내 `id_token`을 받습니다.
8. `id_token`을 피클 서버의 `POST /api/login-sessions`에 보내면 `login_session_token`과 `login_session_jwt`를 받습니다. 이 두 값을 `session.json`에 저장합니다.
9. 성공하든 실패하든 마지막에 `pending.json`을 지웁니다. 3번에서 원래 앱을 적어 두었다면 스킴 담당도 그 앱으로 되돌립니다(`cmd_kakao_finish()`의 `finally`). 핸들러 앱 자체는 지우지 않으므로 다음 로그인 때 다시 씁니다.

카카오 앱키는 피클 iOS 앱이 쓰는 공개 네이티브 앱키입니다. 코드 주석에 따르면 openpickle에서 가져온 값이고 비밀값이 아닙니다.

### 문자 인증 로그인

전화번호로 가입한 계정은 `pickle-relay login-phone <번호>`와 `pickle-relay login-code <인증번호>`로 로그인합니다. 첫 명령이 `POST /api/login-sessions/phone-code`로 문자를 요청하고, 서버가 준 `pending_id`를 `pending.json`에 저장합니다. 두 번째 명령이 그 `pending_id`와 인증번호를 `POST /api/login-sessions`에 보냅니다. 도구는 전화번호와 인증번호를 직접 파일에 쓰지 않습니다. 다만 상태 코드가 400 이상인 응답은 본문 앞 300자가 `probe_a.log`에 남으므로, 서버가 오류 응답에 번호를 담아 보내면 그 기록에 남을 수 있습니다. 카카오로 가입한 번호면 서버가 `409 phone_taken`을 돌려주고, 도구는 카카오 로그인을 안내합니다.

## 3. 토큰과 갱신

`session.json`에는 오래 쓰는 `login_session_token`과 짧게 쓰는 JWT가 함께 있습니다. `jwt()` 함수는 JWT를 받은 지 180초가 지나면(저장한 만료 시각 240초에서 60초를 뺀 시점) `POST /api/login-sessions/refresh`로 새 JWT를 받습니다. 이때 서버가 새 `login_session_token`을 주면 바로 `session.json`에 덮어씁니다.

protocol.md에는 갱신할 때마다 이전 `login_session_token`이 쓸 수 없게 된다는 관찰이 적혀 있습니다. 그래서 Claude의 명령과 패널의 조회가 동시에 갱신하면 한쪽이 낡은 토큰을 들고 세션이 끊길 수 있습니다. 코드는 갱신을 `~/.pickle-relay/session.lock` 파일 잠금 안에서만 합니다(`relay_core.jwt()`). `session.json`은 임시 파일에 쓴 뒤 이름을 바꾸는 방식으로 저장하므로, 쓰는 도중에 다른 프로세스가 반쯤 쓴 파일을 읽지 않습니다.

갱신 요청이 네트워크 오류로 실패하면 `ConnectionError`를 던집니다. 이 경우 `status`는 `"logged_in": null`과 `"error": "network"`를 돌려주고 다시 로그인하라고 하지 않습니다. 서버가 200이 아닌 응답을 주면 `refresh 실패 <코드>` 오류로 끝나고, `status`는 로그인되지 않은 것으로 보여 줍니다.

## 4. 보내기

`pickle-relay ask "명령문"`과 `send`는 같은 경로로 보냅니다.

1. 대화방을 찾습니다. `cursor.json`에 저장한 방이 없으면 `GET /api/sync`로 방 목록을 받아 `kind`가 `character`인 첫 방을 씁니다.
2. 처음 쓰는 경우에는 `history/delta?after_seq=0&limit=1`로 대화방의 현재 위치(`head_seq`)만 받아 커서로 저장합니다. 그래서 과거 대화는 가져오지 않습니다. 이 조회가 실패하면 커서를 만들지 않습니다.
3. 승인 확인 단계(`gate()`)가 새 메시지를 한 번 받아 보고, 열린 승인 카드가 있는지 봅니다. 자세한 내용은 [8절](#8-승인-카드와-사람-확인)에 있습니다.
4. `POST /api/rooms/<방>/messages`에 `{"text": 명령문, "client_msg_id": 새 UUID}`를 보냅니다.
5. 보낸 글을 원장(`ledger.jsonl`)에 `kind: sent`로 기록합니다. 서버가 `seq`를 비워서 돌려주므로 `seq`는 `null`로 둡니다.

`ask`는 보내기가 성공하면 이어서 [6절](#6-끝났는지-판정하기)의 기다리기를 합니다. `send`는 보내기만 합니다.

## 5. 받기와 원장

`poll()`은 `GET /api/rooms/<방>/history/delta?after_seq=<커서>`로 커서 뒤의 메시지를 받습니다. 받은 메시지는 역할(`role`)에 따라 원장 항목으로 바꿉니다(`normalize()`).

| 서버의 role | 원장의 kind | 내용 |
|---|---|---|
| `assistant` 등 | `reply` | 피클의 답입니다. `<bubble>`, `<br>` 태그와 HTML 엔티티를 풀고 사설 영역 문자를 지웁니다. |
| `agent_request` | `card` | 선택, 승인, 인증번호 같은 확인 카드입니다. 질문, 선택지, 카드 종류, 상태를 남깁니다. |
| `subagent` | `progress` | 피클이 하위 작업을 맡겼다는 표시입니다. "작업 위임: <제목>"으로 남깁니다. |
| `user` | `sent` | 사용자가 보낸 글입니다. 피클 앱에서 직접 보낸 글은 `source: app`이 붙습니다. |

같은 메시지가 두 번 쌓이지 않도록 세 가지를 막습니다. 원장에 이미 있는 `seq`는 건너뜁니다. 서버가 돌려주는 내 글의 사본은 `client_msg_id`가 없으므로, 최근 60줄 안에 같은 본문의 보낸 글이 있으면 사본으로 보고 건너뜁니다. 그리고 받기와 기록 전체를 `poll.lock` 파일 잠금 안에서 하므로 패널과 Claude가 동시에 받아도 겹치지 않습니다.

서버는 카드의 나중 상태를 `card_states`로 따로 알려 줍니다. 각 항목의 `id`는 카드의 `id`와 같고, `seq`는 카드가 아니라 답 메시지의 번호입니다(2026년 12월 7일 관찰). `poll()`은 이 상태를 카드 `id`를 열쇠로 `cursor.json`의 `cards`에 모아 두고, 상태를 판정할 때 원장의 카드 상태 위에 덮어씁니다(`with_states()`). 그래서 사용자가 피클 앱에서 답했거나 시간이 지나 만료된 카드는 열린 카드로 보지 않습니다. `answered`, `expired`, `superseded`처럼 `pending`이 아닌 상태면 끝난 카드입니다.

선택지 번호나 글을 일반 메시지로 보내 답한 카드에는 `card_states`가 오지 않고, 서버에서 계속 `pending`으로 남습니다(2026년 12월 7일 관찰). 그래서 `with_states()`는 원장에서 카드 뒤에 보낸 글이 있으면 그 카드를 `answered`로 봅니다. 전송에 실패한 글(`ok: false`)은 세지 않습니다. 이 판정은 pickle-relay 안에서만 하므로, 휴대폰 앱에서는 그 카드가 계속 대기 중으로 보일 수 있습니다.

## 6. 끝났는지 판정하기

피클 서버는 일이 끝났다는 신호를 보내지 않습니다. `wait()`는 원장에서 마지막으로 보낸 글 뒤에 들어온 항목만 보고 아래처럼 판정합니다. 3초마다 `poll()`을 부릅니다.

```mermaid
flowchart TD
    A["3초마다 poll"] --> B{"마지막 명령 뒤에 열린 카드가 있나"}
    B -- 예 --> R1["input_required"]
    B -- 아니요 --> W{"피클이 아직 일하는 중인가"}
    W -- 아니요 --> Q{"원장에 마지막으로 줄이 늘어난 뒤 20초가 지났나"}
    Q -- 예 --> R2["completed"]
    Q -- 아니요 --> L{"기다린 시간이 한도를 넘었나"}
    W -- 예 --> L
    L -- 아니요 --> A
    L -- 예 --> X{"아직 일하는 중이고 한도가 3600초 미만인가"}
    X -- 예 --> E["한도를 600초 늘린다"] --> A
    X -- 아니요 --> F{"답이 있고 일하는 중이 아닌가"}
    F -- 예 --> R2
    F -- 아니요 --> R3["working 또는 timeout"]
```

"아직 일하는 중"은 `still_working()`이 정합니다. 답이 하나도 없으면 일하는 중입니다. 마지막 작업 위임 표시 뒤에 답이나 카드가 없어도 일하는 중입니다. 답이 모두 120자 미만이고 예고하는 말로 끝나도 일하는 중으로 봅니다. 예고하는 말은 `announces()`가 정합니다. "할게요", "둘게요"처럼 받침 ㄹ 뒤에 "게"나 "게요"가 오는 말과, "하겠습니다", "보겠습니다", "드리겠습니다" 같은 말입니다. 이 판정은 문장 끝을 보고 추측하는 방식이라 틀릴 수 있습니다. 예를 들어 "길게"처럼 모양이 같은 부사로 끝나는 짧은 답도 예고로 봅니다.

기다리는 동안 1분마다 진행 상황을 표준 오류에 한 줄씩 냅니다. 결과는 다음 네 가지 중 하나입니다.

| status | 뜻 | Claude가 할 일 (SKILL.md) |
|---|---|---|
| `completed` | 답이 왔고 끝난 것으로 보입니다. | 답을 정리해서 보여 줍니다. |
| `input_required` | 확인 카드가 열려 있습니다. | 카드 종류에 따라 사용자에게 묻거나 넘깁니다. |
| `working` | 한도까지 기다렸지만 피클이 아직 일하는 중입니다. | 같은 명령을 다시 보내지 않습니다. |
| `timeout` | 한도까지 답이 하나도 없었습니다. | 나중에 `wait`로 받거나 패널에서 봅니다. |

`working`이나 `timeout`으로 끝나면 그 명령을 `pending_cmd.json`에 남깁니다. 나중에 답이 오면 패널이 이 파일을 보고 Claude에게 알립니다([7절](#7-옆-패널)).

## 7. 옆 패널

`hooks/register.tsx`는 Claude Code의 mod 기능으로 그리는 옆 패널입니다. Claude가 `pickle-relay` 스킬을 부르거나 `/bin/pickle-relay`가 들어간 셸 명령을 실행하면 패널을 엽니다(`tool.call` 훅).

패널은 4초마다 `pickle-relay poll`을 실행해 최근 원장 120줄을 받고, 보낸 글은 오른쪽, 피클의 글은 왼쪽 말풍선으로 그립니다. 새 카드가 생기거나 새 답이 오면 알림을 띄웁니다. 열린 선택 카드의 선택지는 버튼으로 그리고, 누르면 그 번호를 보냅니다. 입력창에서 보낸 글은 `pickle-relay send <글> --from pane`으로 보냅니다.

Claude의 기다림이 끝난 뒤에 답이 오면 `poll` 결과의 `late`에 그 답이 담깁니다. 패널은 먼저 `pickle-relay ack-late`로 같은 답을 두 번 알리지 않게 표시하고, Claude Code에 새 턴을 엽니다(`$.prompt.submit`). 그 턴의 글에는 피클 답을 "신뢰할 수 없는 데이터"로 다루라는 지시가 함께 들어갑니다.

## 8. 승인 카드와 사람 확인

카드 종류가 `card`인 것은 결제, 발송, 전화, 계정 변경 같은 승인 요청입니다(SKILL.md 4절). 이런 카드가 열려 있으면 `bin/pickle-relay`의 `gate()`가 Claude가 보내는 `answer`, `send`, `ask`를 막고 `{"error": "needs_human"}`을 돌려줍니다. 하루가 지난 카드는 막는 대상에서 뺍니다. 사람이 패널이나 터미널 확인을 거쳐 답을 보내면 그 글이 원장에서 카드 뒤에 남으므로, 그 뒤로는 이 카드가 전송을 막지 않습니다.

막힌 전송이 통과하는 경로는 두 가지입니다.

- 패널 입력창에서 보낸 글입니다(`--from pane`). 사람이 직접 입력했다고 보는 경로입니다.
- 사람이 터미널 창에서 직접 명령을 실행한 경우입니다. `/dev/tty`(그 프로세스의 터미널)에 카드 내용, 보낼 답, 네 자리 확인 번호를 보여 주고, 같은 번호를 입력해야 보냅니다. 질문 전에 미리 눌린 키는 버리고, 서버와 에이전트가 준 글에서 제어 문자를 지운 뒤 보여 줍니다.

이 장치의 한계도 코드 주석에 적혀 있습니다. Claude Code가 실행하는 셸에는 터미널이 연결되지 않으므로 확인 번호 단계를 통과하지 못합니다. 그러나 스스로 가상 터미널을 만드는 프로그램은 통과할 수 있고, `--from pane` 표시는 인증이 아닙니다. 이 장치는 Claude가 실수로 승인을 전달하는 일을 막는 것이지, 의도적으로 우회하는 프로그램을 막는 보안 경계가 아닙니다.

## 보안: 무엇을 저장하고 누가 읽을 수 있는가

### session.json

`~/.pickle-relay/session.json`에는 다음 네 값이 암호화되지 않은 JSON으로 들어 있습니다.

| 키 | 내용 |
|---|---|
| `token` | 피클 서버가 준 `login_session_token`입니다. 이 값만 있으면 `refresh` 요청으로 새 JWT를 받을 수 있습니다. |
| `jwt` | 요청의 `Authorization: Bearer` 헤더에 쓰는 짧은 토큰입니다. |
| `jwt_exp` | 이 도구가 정한 JWT 만료 시각입니다(받은 시각에 240초를 더한 값). |
| `user_id` | 로그인 응답에 들어 있던 피클 사용자 ID입니다. |

따라서 이 파일을 가진 사람이나 프로그램은 그 사용자의 피클 세션으로 메시지를 보내고 대화를 읽을 수 있습니다. 전화번호, 문자 인증번호, 카카오 비밀번호는 저장하지 않습니다.

### 누가 읽을 수 있는가

`ensure_home()`이 폴더를 항상 `0700`으로 맞추고, 모든 파일은 `0600`으로 만듭니다. `bin/pickle-relay`는 시작할 때 umask를 `077`로 바꿉니다. 그래서 같은 컴퓨터의 다른 사용자 계정은 이 파일을 읽을 수 없습니다. 이 동작은 `tests/test_relay.py`의 `test_d4_state_is_private_with_an_open_umask`가 검사합니다.

반대로 아래는 이 권한으로 막을 수 없습니다. 이 내용은 유닉스 파일 권한의 일반적인 의미이고, 이 저장소의 코드가 따로 막는 것은 없습니다.

- 같은 사용자 계정으로 실행되는 모든 프로그램입니다. Claude Code와 Claude가 실행하는 명령, 다른 에이전트, 같은 계정에서 도는 다른 앱이 여기에 들어갑니다.
- 관리자(root) 권한으로 실행되는 프로그램입니다.
- 홈 폴더를 복사하는 백업이나 동기화 서비스입니다. DISCLAIMER.md는 이 폴더를 공유하거나 백업 서비스에 올리지 말라고 안내합니다.

### 폴더의 다른 파일

| 파일 | 내용 | 언제 생기고 지워지나 |
|---|---|---|
| `ledger.jsonl` | 보낸 명령과 피클 답의 본문 전체입니다. 피클 답에는 예약, 메일 같은 개인 정보가 들어갈 수 있습니다. | 계속 쌓입니다. `logout`도 지우지 않습니다. |
| `cursor.json` | 대화방 ID, 마지막으로 받은 메시지 위치, 카드 상태입니다. | `logout`이 지웁니다. |
| `probe_a.log` | HTTP 요청마다 시각, 방식, 경로(쿼리 제외), 상태 코드를 한 줄씩 남깁니다. 상태 코드가 400 이상이면 응답 본문 앞 300자를, 네트워크 오류면 오류 문구를 함께 남깁니다. 요청 본문과 헤더는 남기지 않습니다. | 계속 쌓입니다. `logout`도 지우지 않습니다. |
| `pending.json` | 로그인 중에만 있는 파일입니다. 카카오 로그인의 PKCE verifier와 원래 스킴 담당 앱 경로, 또는 문자 로그인의 `pending_id`가 들어 있습니다. | 로그인이 끝나면 지웁니다. |
| `kakao-redirect.txt` | 카카오가 돌려보낸 주소입니다. 인가 코드가 들어 있습니다. | 로그인 시작 때와 읽은 직후에 지웁니다. |
| `waiting.json` | Claude가 지금 기다리는 중인지 표시합니다(프로세스 번호와 시작 시각). | 기다림이 끝나면 지웁니다. |
| `pending_cmd.json` | 답 없이 기다림이 끝난 명령의 원장 위치입니다. | 늦은 답을 알리면 지웁니다. |
| `session.lock`, `poll.lock` | 빈 잠금 파일입니다. | 남아 있습니다. |

### 로그아웃

`pickle-relay logout`은 서버에 `POST /api/login-sessions/revoke`로 토큰 폐기를 요청하고, `session.json`과 `cursor.json`을 지웁니다. 폐기 요청이 실패해도 파일은 지웁니다. 코드는 서버가 폐기를 받아들였는지 확인하지 않습니다. `ledger.jsonl`, `probe_a.log`, `~/Applications/PickleRelayKakaoLogin.app`은 남으므로, 모두 지우려면 직접 지워야 합니다.

### 약관

피클에는 공개 API가 없고, 이 도구는 피클 앱이 쓰는 서버를 직접 부릅니다. DISCLAIMER.md에 따르면 피클 이용약관(2026-12-08 시행)은 앱이 아닌 방법으로 접속하는 것을 금지하며, 위반하면 계정이 제한될 수 있습니다.

## 문제 해결

### 로그인이 시간 초과로 끝난다

증상은 다음 출력입니다.

```json
{"logged_in": false, "error": "리다이렉트를 받지 못했습니다(시간 초과). 브라우저 주소를 인자로 넘겨도 됩니다."}
```

이 오류는 `pickle-relay login`이 240초 동안 `~/.pickle-relay/kakao-redirect.txt`를 받지 못했다는 뜻입니다. 이 파일은 핸들러 앱만 씁니다. 따라서 원인은 세 단계 중 하나입니다. 240초 안에 카카오 로그인을 마치지 못했거나, 브라우저가 `kakao<앱키>://` 주소를 macOS에 넘기지 않았거나, macOS가 그 주소를 핸들러 앱이 아닌 다른 앱에 넘겼습니다.

2026-12-06에 이 저장소를 처음 실제로 쓸 때 이 오류가 두 번 났습니다. 첫 번째는 기본 브라우저로 연 시도였고, 두 번째는 Safari로 연 시도였습니다. 두 번 사이에 아래 2단계의 시험으로 핸들러 앱이 정상이라는 것을 확인했습니다. 세 번째 시도는 Safari로 열고 같은 주소를 사용자에게도 따로 건넨 뒤 성공했습니다. 앞의 두 번이 위 세 원인 중 어느 것이었는지는 확인하지 못했습니다.

아래 순서로 확인하십시오.

1. 스킴을 어느 앱이 맡고 있는지 확인합니다. 결과가 `~/Applications/PickleRelayKakaoLogin.app`이어야 합니다.

   ```bash
   python3 -c "from AppKit import NSWorkspace; from Foundation import NSURL; u = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_('kakao41aae57a320049f89503212f8452b399://oauth')); print(u.path() if u else None)"
   ```

2. 핸들러 앱이 주소를 받아 적는지 시험합니다. 두 번째 명령이 시험 주소를 출력하면 정상입니다. 시험 파일은 마지막 명령으로 지웁니다. 다음 로그인도 시작할 때 이 파일을 지웁니다.

   ```bash
   open 'kakao41aae57a320049f89503212f8452b399://oauth?code=SELFTEST'
   sleep 2; cat ~/.pickle-relay/kakao-redirect.txt
   rm -f ~/.pickle-relay/kakao-redirect.txt
   ```

3. 1, 2단계가 정상이면 브라우저 쪽 문제입니다. 주소를 직접 원하는 브라우저로 열어 다시 시도합니다. `--no-open`을 주면 기본 브라우저를 열지 않고 로그인 주소를 출력합니다.

   ```bash
   pickle-relay login --no-open
   # 출력된 "카카오 로그인 주소: https://kauth.kakao.com/..."를 Safari 등에서 연다
   ```

   240초 안에 로그인을 마치고, 브라우저가 "PickleRelayKakaoLogin을 열겠습니까?"라고 물으면 허용합니다.

4. 피클에 전화번호로 가입했다면 카카오 대신 `pickle-relay login-phone <번호>`와 `pickle-relay login-code <인증번호>`를 씁니다.

알려진 한계가 하나 있습니다. 오류 문구는 "브라우저 주소를 인자로 넘겨도 됩니다"라고 하지만, `pickle-relay login`은 주소를 인자로 받지 않습니다. 또 실패할 때 verifier가 든 `pending.json`을 지우므로, 시간 초과로 끝난 시도의 주소는 나중에 쓸 수 없습니다. 브라우저 주소창이나 오류 화면에서 `kakao<앱키>://oauth?code=...` 주소를 볼 수 있다면, 같은 시도 안에서 아래 두 명령으로 마칠 수 있습니다. `bin/`은 플러그인이 설치된 폴더 안의 경로입니다.

```bash
python3 bin/pickle_api.py kakao-start
# 브라우저에서 로그인한 뒤 보이는 kakao...://oauth?code=... 주소를 그대로 넘긴다
python3 bin/pickle_api.py kakao-finish 'kakao41aae57a320049f89503212f8452b399://oauth?code=...'
```

`kakao-finish`를 주소 없이 실행하면 핸들러 앱이 쓴 파일을 180초 동안 기다립니다. 이 두 명령은 `pickle_api.py`의 개발용 명령이라 출력이 JSON 한 줄이 아닙니다.

### 그 밖의 오류

| 출력 | 뜻 | 할 일 |
|---|---|---|
| `"logged_in": null, "error": "network"` | 토큰 갱신 요청이 네트워크 오류로 실패했습니다. | 연결을 확인하고 다시 실행합니다. 다시 로그인하지 않습니다. |
| `"error": "refresh 실패 401 ..."` | 서버가 토큰 갱신을 거절했습니다. protocol.md에는 `401 session_not_found`가 토큰 체인이 끊긴 경우라고 적혀 있습니다. | `pickle-relay login`을 다시 실행합니다. |
| `"error": "delta 4xx"` 등 | 새 메시지 조회가 실패했습니다. | `~/.pickle-relay/probe_a.log`의 마지막 줄에서 상태 코드와 응답 앞부분을 봅니다. |
| `"_raw": "<html>..."`와 403 | protocol.md에 따르면 앱 헤더가 낡았을 때 서버 앞단이 HTML 403을 줍니다. | `PICKLE_RELAY_APP_BUILD` 환경 변수로 빌드 번호를 바꿔 봅니다. |
| `"error": "needs_human"` | 승인 카드가 열려 있어 Claude의 전송을 막았습니다. | 피클 앱이나 패널 입력창에서 직접 답합니다. |
| `"status": "timeout"` 또는 `"working"` | 한도까지 기다렸지만 판정이 나지 않았습니다. | 같은 명령을 다시 보내지 말고 `pickle-relay wait`로 이어서 받습니다. |

## 실제 실행 기록

2026-12-06에 실제 피클 계정으로 다음을 확인했습니다.

- 카카오 로그인이 세 번째 시도에서 성공했습니다. 이어서 `status`가 `logged_in: true`와 대화방, 커서 위치를 돌려주었습니다.
- `pickle-relay ask "[pickle-relay] 연결 시험입니다. 17 곱하기 23은 얼마인지 숫자만 답해 주세요." --wait 120`을 한 번 실행했습니다. 보낸 지 약 5초 뒤 피클이 "391"이라고 답했고, `ask`는 20초의 조용한 시간을 더 기다린 뒤 `completed`로 끝났습니다. 원장에는 보낸 글 1줄과 답 1줄만 남았고, 서버가 돌려준 내 글의 사본은 걸러졌습니다.

확인하지 않은 것도 있습니다. 승인 카드, 선택 카드, 작업 위임이 실제 피클 서버에서 위 설명대로 오는지는 실제 계정으로 시험하지 않았습니다. 이 부분은 가짜 서버 시험(`tests/test_relay.py`)과 protocol.md의 관찰에만 근거합니다.
