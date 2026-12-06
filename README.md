# pickle-relay (피클 릴레이)

> [!WARNING]
> 비공식 도구입니다. Pickle, Inc.와 관련이 없습니다. 피클 앱이 쓰는 비공개 서버에 직접 접속하므로, 사용하면 피클 이용약관을 위반할 수 있습니다. 계정 제한을 포함한 그 위험은 사용하는 사람이 직접 집니다. 자세한 내용은 [DISCLAIMER.md](DISCLAIMER.md)에 있습니다.
>
> Unofficial tool, not affiliated with Pickle, Inc. Using it may violate Pickle's Terms of Service. You use it at your own risk.

Claude Code에서 피클(Pickle)에게 일을 맡기고 답을 받아 오는 플러그인입니다. [fivetaku/oheasy](https://github.com/fivetaku/oheasy)(MIT) 0.3.7을 그대로 가져와서, 실제로 재현한 결함 4건을 고치고 승인 카드에 사람 확인 단계를 넣은 판입니다.

사용 방법은 oheasy와 같습니다. "피클한테 토요일 저녁 2명 예약 알아봐 줘"라고 말하면 Claude가 빠진 조건을 묻고, 피클이 한 번에 알아듣는 명령문으로 바꿔 보냅니다. 피클의 답과 진행 상황, 확인 요청은 옆 패널에 메신저처럼 쌓입니다.

피클 서버에 어떻게 로그인하고, 메시지를 어떻게 보내고 받는지는 [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)에 그림과 함께 자세히 적었습니다. 세션 파일에 무엇이 저장되고 누가 읽을 수 있는지, 로그인이 시간 초과로 끝날 때 확인할 순서도 같은 문서에 있습니다.

## oheasy와 다른 점

| 문제 (oheasy 0.3.7) | pickle-relay |
|---|---|
| 기록이 400줄을 넘으면, 피클 답이 왔는데도 `wait`가 시간 초과를 돌려줍니다. 늦은 답 알림도 같은 이유로 빠집니다. | 기록 파일 전체를 기준으로 위치를 셉니다. |
| 사용자가 앱에서 답한 카드를 계속 "입력 필요"로 판정합니다. 서버가 알려 준 카드 상태를 상태 판정에 쓰지 않았습니다. | 서버의 카드 상태를 `wait`, `status`, 늦은 답 판정에 모두 반영합니다. |
| 네트워크 오류나 세션 만료 때 오류 추적이 출력되고 JSON 한 줄이 나오지 않습니다. | 어떤 실패에서도 표준 출력에 JSON 한 줄을 냅니다. 로그인 안내 문구는 표준 오류로 보냅니다. |
| 상태 폴더가 0755이고, 잠금 파일과 통신 기록이 0644입니다. 같은 컴퓨터의 다른 사용자가 읽을 수 있습니다. | 폴더는 0700, 파일은 모두 0600입니다. |
| 결제, 발송, 전화 승인을 Claude가 하지 않는다는 규칙이 문서에만 있습니다. | 승인 카드가 열려 있으면 Claude가 보내는 `answer`, `send`, `ask`를 막고 `needs_human`을 돌려줍니다. 사람이 패널에서 보내거나, 터미널에서 일회용 확인 번호를 입력해야 통과합니다. |

각 항목은 `tests/test_relay.py`의 시험이 확인합니다. 이 시험은 루프백 주소의 가짜 서버만 쓰고, 실제 피클 서버에는 접속하지 않습니다. oheasy 0.3.7 코드에 같은 시험을 돌리면 8개 중 7개가 실패하고, 이 저장소의 코드에서는 8개가 모두 통과합니다.

```
python3 -I tests/test_relay.py
```

상태 폴더는 `~/.pickle-relay/`입니다. oheasy와 같은 폴더를 쓰면 회전형 세션 토큰이 두 프로그램 사이에서 끊기므로 이름을 나눴습니다. oheasy를 함께 설치했다면 로그인은 따로 한 번 더 해야 합니다.

## 설치

```
/plugin install pickle-relay --marketplace grow1023/pickle-relay
```

Claude Code 2.1.275보다 오래된 판에서는 `/plugin marketplace add grow1023/pickle-relay` 다음에 `/plugin install pickle-relay`를 실행합니다.

설치한 뒤 Claude Code를 다시 시작하고 `/pickle-relay login`을 실행합니다. 카카오 계정이면 브라우저에서 로그인만 누르면 됩니다.

## 꼭 알아 둘 점

이 도구는 비공식 도구입니다. 피클에는 공개 API가 없어서, 피클 앱이 쓰는 비공개 서버를 직접 호출합니다. 피클 이용약관(2026-12-08 시행)은 앱이 아닌 방법으로 접속하는 것을 금지하고, 위반하면 계정을 제한할 수 있다고 적고 있습니다. 본인 계정으로, 그 위험을 이해한 상태에서만 쓰십시오. 자세한 내용은 [DISCLAIMER.md](DISCLAIMER.md)에 있습니다.

`--from pane` 표시는 인증이 아닙니다. 승인 확인 단계는 Claude가 실수로 승인을 전달하는 일을 막지만, 의도적으로 우회하는 프로그램까지 막지는 못합니다.

## 요구 사항

- 패널(mod)을 지원하는 Claude Code
- macOS, Python 3.9 이상 (카카오 로그인에는 pyobjc)
- 피클 계정

## 라이선스

MIT입니다. 원본 저작권(fivetaku)과 이 판의 저작권을 [LICENSE](LICENSE)에 함께 적었습니다. 피클은 Pickle, Inc.의 서비스이고, 이 도구는 Pickle, Inc.와 관련이 없습니다.
