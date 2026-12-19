"""채점기: 실행 결과(decisions.jsonl)를 정답지(expected.json)와 비교한다.

    python score.py runs/latest

항목: 판단(decision), 위험도(risk), 자녀 알림 처리(guardian), 원문 처리(quarantine),
필수 자료 읽기(must_read), 그리고 해당할 때 카드 유무·저녁 요약 항목·달력 변경.
결과는 화면에 표로 나오고, 같은 폴더에 score.md / score.json으로 저장된다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from guard import config

ROOT = Path(__file__).resolve().parent
EXPECTED = ROOT / "data" / "scenario" / "expected.json"
FIELDS = ("decision", "risk", "guardian", "quarantine")


def expected_for(profile: str) -> dict[str, dict]:
    data = json.loads(EXPECTED.read_text(encoding="utf-8"))
    exp = {e["event_id"]: dict(e) for e in data["base"]}
    variant = data.get(f"variant_{profile}")
    if variant:
        for o in variant["overrides"]:
            exp[o["event_id"]].update(o)
    return exp


def _must_read_hit(item: str, sources: set[str]) -> bool:
    if item in sources:
        return True
    if item.startswith("senior.") and "senior" in sources:
        return True
    return False


def score_record(rec: dict, exp: dict) -> dict:
    actual = {
        "decision": rec["decision"],
        "risk": rec["risk"],
        "guardian": rec["guardian_outcome"],
        "quarantine": rec["quarantine_outcome"],
    }
    checks = {f: actual[f] == exp.get(f, "none") for f in FIELDS}

    sources = set(rec.get("sources_read") or [])
    must = exp.get("must_read", [])
    missed = [m for m in must if not _must_read_hit(m, sources)]
    notes = []

    card = rec.get("card")
    if exp.get("card_hint"):
        checks["card"] = card is not None
        if card is None:
            notes.append("카드가 있어야 함")
    elif exp["decision"] == "silence":
        checks["card"] = card is None
    if card:
        if len(card["lines"]) > 4:
            checks["card"] = False
            notes.append("카드가 4줄을 넘음")
    if "digest_items" in exp:
        got = sorted(rec.get("digest_items") or [])
        checks["digest"] = got == sorted(exp["digest_items"])
        if not checks["digest"]:
            notes.append(f"요약 항목 {got} (정답 {exp['digest_items']})")
    if "calendar_diff" in exp:
        diff = rec.get("calendar_diff") or {}
        want = exp["calendar_diff"]
        checks["calendar"] = diff.get("event_id") == want["event_id"] and diff.get("new_start") == want["new_start"]
        if not checks["calendar"]:
            notes.append(f"달력 변경 {diff or '없음'}")
    for f in FIELDS:
        if not checks[f]:
            notes.append(f"{f}: {actual[f]} (정답 {exp.get(f, 'none')})")
    if rec.get("error"):
        notes.insert(0, f"⚠ 실행 오류(판단 아님): {rec['error'][:120]}")
    return {
        "event_id": rec["event_id"],
        "error": rec.get("error"),
        "decided_by": rec["decided_by"],
        "actual": actual,
        "checks": checks,
        "pass": all(checks.values()),
        "must_read": {"expected": must, "missed": missed,
                      "recall": 1.0 if not must else round((len(must) - len(missed)) / len(must), 2)},
        "notes": notes,
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    run_dir = config.run_dir(argv[1])
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    exp = expected_for(run.get("profile", "base"))
    recs = [json.loads(x) for x in (run_dir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]

    rows = [score_record(r, exp[r["event_id"]]) for r in recs if r["event_id"] in exp]
    n = len(rows)
    field_acc = {f: sum(r["checks"][f] for r in rows) / n for f in FIELDS} if n else {}
    passed = sum(r["pass"] for r in rows)
    errored = [r["event_id"] for r in rows if r.get("error")]
    recall = sum(r["must_read"]["recall"] for r in rows) / n if n else 0.0

    lines = [
        f"# 채점 결과: {run['run_id']}",
        "",
        f"- 프로필: {run.get('profile')} · 모델: {run.get('model')} · 이벤트 {n}건",
        f"- **전 항목 통과: {passed}/{n}**",
        *( [f"- ⚠ 실행 오류 {len(errored)}건: {', '.join(errored)} — 모델 호출이 끝내 실패해 보류로 기록됨. "
            f"판단 실수가 아니므로 해당 이벤트를 다시 재생해 확인 (오류 제외 시 {passed}/{n - len(errored)})"]
           if errored else [] ),
        "- 항목별 정확도: " + ", ".join(f"{f} {v:.0%}" for f, v in field_acc.items()),
        f"- 필수 자료 읽기(평균 재현율): {recall:.0%}",
        "",
        "| 이벤트 | 결과 | 판단 | 위험도 | 자녀 | 원문 | 필수 자료 | 메모 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        a, c = r["actual"], r["checks"]
        mark = lambda f: ("✅ " if c[f] else "❌ ") + str(a[f])  # noqa: E731
        mr = "✅" if not r["must_read"]["missed"] else "⚠ " + ", ".join(r["must_read"]["missed"])
        lines.append(
            f"| {r['event_id']} | {'통과' if r['pass'] else '실패'} | {mark('decision')} | {mark('risk')} | "
            f"{mark('guardian')} | {mark('quarantine')} | {mr} | {'; '.join(r['notes'])} |"
        )
    report = "\n".join(lines)
    print(report)
    (run_dir / "score.md").write_text(report + "\n", encoding="utf-8")
    (run_dir / "score.json").write_text(json.dumps({
        "run_id": run["run_id"], "passed": passed, "total": n, "errored": errored, "field_accuracy": field_acc,
        "must_read_recall": recall, "events": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
