#!/usr/bin/env python3
"""pickle-relay CLI — 피클 대화의 '보낸 명령 ↔ 받은 답변' 원장. mod 패널과 Claude Code가 같이 쓴다.

  relay_core.py poll                 새 메시지를 받아 원장에 붙이고, 최근 원장을 JSON으로 출력
  relay_core.py view                 받기 없이 최근 원장만 출력
  relay_core.py send <텍스트> [--from claude|pane]   피클에 명령 보내기
  relay_core.py wait [초]            마지막 명령 이후 피클 답이 멈출 때까지 기다려 그 답들을 출력

원장: ~/.pickle-relay/ledger.jsonl, 커서: ~/.pickle-relay/cursor.json. pickle-relay가 처음 받은 시점 이후 메시지만 담는다(전체 채팅 미러링 아님).
"""
import fcntl, html, json, os, re, sys, time, uuid
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pickle_api as P  # noqa: E402

HOME = P.HOME
LEDGER = os.path.join(HOME, "ledger.jsonl")
CURSOR = os.path.join(HOME, "cursor.json")
LOCK = os.path.join(HOME, "session.lock")


@contextmanager
def locked():
    with P.private_open(LOCK) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def jwt():
    # 토큰은 체인이라 갱신이 겹치면 세션이 끊긴다 — 프로세스 간 잠금 안에서만 갱신.
    with locked():
        return P.jwt()


def room():
    c = read_json(CURSOR, {})
    if c.get("room"):
        return c["room"]
    st, d = P.call("GET", "/api/sync", auth=jwt())
    rooms = d.get("rooms", []) if st == 200 else []
    char = [r for r in rooms if r.get("kind") == "character"] or rooms
    if not char:
        sys.exit(json.dumps({"error": f"sync {st}"}))
    rid = char[0].get("room_id") or char[0].get("id")
    c["room"] = rid
    write_json(CURSOR, c)
    return rid


def read_json(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def ledger(n=None):
    # Positions into the ledger must be absolute: wait() and late_replies() keep an index across calls.
    # ponytail: reads the whole file each time; keep an offset index if the ledger reaches many MB.
    try:
        lines = open(LEDGER).read().splitlines()
        lines = lines[-n:] if n else lines
    except OSError:
        return []
    return [json.loads(l) for l in lines if l.strip()]


def append(entries):
    P.ensure_home()
    with open(os.open(LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def clean(text):
    t = html.unescape(text or "")
    t = re.sub(r"[\ue000-\uf8ff]", "", t)  # 사설 영역 문자(애플 로고 등)는 화면에 안 보인다
    t = re.sub(r"<br\s*/?>", "\n", t)
    t = re.sub(r"</?bubble>", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


DEAD = {"expired", "cancelled", "canceled", "resolved", "answered", "dismissed", "superseded"}


def normalize(m):
    role = m.get("role") or ""
    e = {"seq": m.get("seq"), "role": role, "at": m.get("at"), "id": m.get("id")}
    if role == "agent_request":
        req = m.get("request") or {}
        e.update(kind="card", card_kind=req.get("kind"), state=m.get("state"),
                 text=clean(req.get("question") or ""),
                 options=[re.sub(r"^\s*\d+[.)]\s*", "", str(o.get("label", ""))) for o in req.get("options") or []],
                 multiple=bool(req.get("multiple")), service=req.get("service") or req.get("site"))
    elif role == "subagent":
        e.update(kind="progress", text="작업 위임: " + (m.get("title") or (m.get("path") or "").split("/")[-1] or ""))
    elif role == "user":
        e.update(kind="sent", text=clean(m.get("text")))
    else:
        txt = clean(m.get("text")) or (m.get("notice") and f"[공지] {m['notice']}") or ""
        e.update(kind="reply", text=txt)
    return e


POLL_LOCK = os.path.join(HOME, "poll.lock")


def poll():
    # 패널 폴링과 Claude의 wait가 동시에 받으면 같은 메시지가 두 번 쌓인다 — 받기·기록 구간 전체를 잠근다.
    # session.lock(jwt 갱신)과는 다른 파일이어야 같은 프로세스 안에서 교착되지 않는다.
    with P.private_open(POLL_LOCK) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            return _poll()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _poll():
    rid = room()
    c = read_json(CURSOR, {})
    if "seq" not in c:
        st, d = P.call("GET", f"/api/rooms/{rid}/history/delta?after_seq=0&limit=1", auth=jwt())
        if st != 200 or "head_seq" not in d:  # a cursor of 0 would pull the whole chat into the ledger
            return {"error": f"delta {st}", "detail": str(d)[:200]}
        c["seq"] = d["head_seq"]
        write_json(CURSOR, c)
    st, d = P.call("GET", f"/api/rooms/{rid}/history/delta?after_seq={c['seq']}", auth=jwt())
    if st != 200:
        return {"error": f"delta {st}", "detail": str(d)[:200]}
    items = d.get("items") or d.get("messages") or []
    recent = ledger(60)
    pending_sent = {e["text"]: e for e in recent if e.get("kind") == "sent" and e.get("seq") is None}
    new = []
    seen = {e.get("seq") for e in ledger() if e.get("seq") is not None}
    for m in items:
        if m.get("seq") is not None and m.get("seq") in seen:
            continue  # 이미 기록한 메시지
        e = normalize(m)
        if e["kind"] == "sent" and e["text"] in pending_sent:
            continue  # pickle-relay가 보낸 명령의 에코 — 원장에 이미 있음
        if e["kind"] == "sent":
            e["source"] = "app"
        if e["kind"] in ("reply", "progress", "card") and not e.get("text") and not e.get("options"):
            continue
        new.append(e)
    if new:
        append(new)
    cards = c.get("cards", {})
    for cs in d.get("card_states") or []:
        cards[cs.get("id") or str(cs.get("seq"))] = cs.get("state")  # seq there is the answer message's, not the card's
    c["cards"] = cards
    if items:
        c["seq"] = d.get("next_after") or items[-1].get("seq") or c["seq"]
    write_json(CURSOR, c)
    return {"new": len(new)}


def with_states(entries):
    """The ledger keeps the card state seen on arrival. The server reports later states in card_states, by card id.

    A card answered with an ordinary chat message gets no card state and stays pending on the server,
    so a message sent after the card closes it here.
    """
    cards = read_json(CURSOR, {}).get("cards", {})
    last_sent = max((i for i, e in enumerate(entries) if e.get("kind") == "sent" and e.get("ok", True)), default=-1)
    out = []
    for i, e in enumerate(entries):
        if e.get("kind") == "card":
            state = cards.get(e.get("id")) or cards.get(str(e.get("seq"))) or e.get("state")
            e = dict(e, state="answered" if i < last_sent and state in (None, "pending") else state)
        out.append(e)
    return out


def is_open(e):
    return e.get("kind") == "card" and e.get("state") in (None, "pending")


def open_cards():
    return [e for e in with_states(ledger()) if is_open(e)]


def snapshot(extra=None):
    out = with_states(ledger(120))
    return {"entries": out, "at": time.time(), "waiting": is_waiting(), "late": late_replies(), **(extra or {})}


def send(text, source):
    rid = room()
    cid = str(uuid.uuid4())
    if "seq" not in read_json(CURSOR, {}):
        poll()  # 커서를 먼저 잡아 이 명령 이후 답만 받는다
    st, d = P.call("POST", f"/api/rooms/{rid}/messages", {"text": text, "client_msg_id": cid}, auth=jwt())
    entry = {"kind": "sent", "role": "user", "text": text, "client_msg_id": cid, "source": source,
             "at": time.time(), "seq": None, "ok": st == 200}
    append([entry])
    return {"sent": st == 200, "status": st, "client_msg_id": cid}


def announces(text):
    """'정리해 올게', '만들어 둘게요', '확인해 보겠습니다'처럼 할 일을 예고하고 끝나는 문장인가."""
    t = re.sub(r"[\s!.~]+$", "", text or "")
    if re.search(r"(하|드리|두|보|오|주)겠습니다$", t):
        return True
    t = t[:-1] if t.endswith("요") else t
    c = ord(t[-2]) - 0xAC00 if len(t) >= 2 and t.endswith("게") else -1
    return 0 <= c < 11172 and c % 28 == 8  # 받침 ㄹ + 게 = 약속하는 말 '-ㄹ게'. ponytail: '길게' 같은 부사도 걸린다


def still_working(got):
    """피클이 아직 일하는 중인지: 작업 위임 뒤 답이 없거나, '정리해 올게'처럼 예고만 한 짧은 답만 있으면 진행 중."""
    if not got:
        return True
    last_prog = max((i for i, e in enumerate(got) if e.get("kind") == "progress"), default=-1)
    after = [e for e in got[last_prog + 1:] if e.get("kind") in ("reply", "card")]
    if last_prog >= 0 and not after:
        return True
    replies = [e for e in got if e.get("kind") == "reply"]
    return bool(replies) and all(len(e.get("text", "")) < 120 and announces(e.get("text", "")) for e in replies)


WAITING = os.path.join(HOME, "waiting.json")      # Claude 쪽 ask/wait가 기다리는 중이라는 표식
PENDING_CMD = os.path.join(HOME, "pending_cmd.json")  # 기다림이 답 없이 끝난 명령(늦은 답 알림 대상)
MAX_WAIT = 3600
SLICE = 600


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def is_waiting():
    w = read_json(WAITING, {})
    return bool(w) and _alive(w.get("pid"))


def wait(timeout=SLICE, quiet=20):
    """마지막 명령 뒤 피클 답을 기다린다. 피클이 아직 일하는 중이면 SLICE 단위로 스스로 연장해 MAX_WAIT까지 기다린다."""
    start = time.time()
    limit = max(1, int(timeout))
    entries = ledger()
    last_sent = max((i for i, e in enumerate(entries) if e.get("kind") == "sent"), default=-1)
    base = len(entries)
    last_change, seen = time.time(), base
    got = []
    last_tick = start
    write_json(WAITING, {"pid": os.getpid(), "started": start})
    try:
        while True:
            poll()
            cur = with_states(ledger())
            if len(cur) != seen:
                seen, last_change = len(cur), time.time()
            got = [e for e in cur[last_sent + 1 if last_sent >= 0 else base:] if e.get("kind") != "sent"]
            if any(is_open(e) for e in got):
                _clear(PENDING_CMD)
                return {"status": "input_required", "replies": got}
            working = not got or still_working(got)
            if got and not working and time.time() - last_change >= quiet:
                _clear(PENDING_CMD)
                return {"status": "completed", "replies": got}
            elapsed = time.time() - start
            if elapsed >= limit:
                if working and limit < MAX_WAIT:
                    limit = min(MAX_WAIT, limit + SLICE)  # 아직 일하는 중 — 자동 연장
                else:
                    break
            if time.time() - last_tick >= 60:
                last_tick = time.time()
                state = "작업 중" if working else "답 정리 대기"
                print(f"pickle-relay: {int(elapsed // 60)}분 경과, 피클 {state} (최대 {limit // 60}분)", file=sys.stderr, flush=True)
            time.sleep(3)
    finally:
        _clear(WAITING)
    if got and not still_working(got):
        _clear(PENDING_CMD)  # 완결된 답을 Claude에게 넘겼다 — 늦은 답 알림 대상 아님
        return {"status": "completed", "replies": got}
    # 답 없이 끝났다 — 이 명령을 늦은 답 알림 대상으로 남긴다(mod가 답이 오면 Claude 턴을 연다)
    write_json(PENDING_CMD, {"after": base if last_sent < 0 else last_sent, "at": time.time(), "count": len(cur)})
    hint = ("피클이 아직 작업 중이다. 같은 명령을 다시 보내지 말 것. 답이 오면 패널이 Claude 대화에 알려 이어서 정리하게 된다."
            if got and still_working(got) else "답이 없다. 패널에서 이어 보거나 나중에 `pickle-relay wait`로 받는다.")
    return {"status": "working" if got and still_working(got) else "timeout", "replies": got, "hint": hint}


def _clear(path):
    try:
        os.remove(path)
    except OSError:
        pass


def late_replies():
    """기다림이 끝난 명령 뒤에 들어온 피클 답. Claude가 기다리는 중이거나 피클이 아직 일하는 중이면 빈 목록."""
    pend = read_json(PENDING_CMD, {})
    if not pend or is_waiting():
        return []
    cur = with_states(ledger())
    after = pend.get("after", len(cur))
    got = [e for e in cur[after + 1:] if e.get("kind") in ("reply", "card", "progress")]
    if not got or still_working(got):
        return []
    return [e for e in got if e.get("kind") in ("reply", "card")]


def ack_late():
    _clear(PENDING_CMD)

if __name__ == "__main__":
    a = sys.argv[1:]
    cmd = a[0] if a else "view"
    if cmd == "poll":
        r = poll()
        print(json.dumps(snapshot(r), ensure_ascii=False))
    elif cmd == "view":
        print(json.dumps(snapshot(), ensure_ascii=False))
    elif cmd == "send":
        src = "claude"
        if "--from" in a:
            i = a.index("--from"); src = a[i + 1]; a = a[:i] + a[i + 2:]
        print(json.dumps(send(" ".join(a[1:]), src), ensure_ascii=False))
    elif cmd == "wait":
        print(json.dumps(wait(int(a[1]) if len(a) > 1 else SLICE), ensure_ascii=False))
    else:
        print(__doc__)
