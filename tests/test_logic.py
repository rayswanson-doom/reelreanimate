"""Framework-free logic: contract validation, the review/fix loop, prompts, the store, quality presets."""
import asyncio
import json
import re

import pytest

from src import contract, prompts, review, store


# ---- contract ----
def test_contract_rejects_non_json_and_accepts_empty_unknown():
    assert contract.check_file("plan.json", "{nope")[0].startswith("plan.json: not valid JSON")
    assert contract.check_file("notes/other.json", "{}") == []


def test_contract_accepts_bom():
    assert contract.check_file("notes/x.json", "﻿{}") == []


# ---- review loop ----
def run(c):
    return asyncio.run(c)


def test_review_passes_first_round():
    async def rv(n): return {"pass": True}
    async def fx(r, n): raise AssertionError("no fix expected")
    res = run(review.review_fix(review=rv, verdict=lambda r, n: "passed", limit=lambda r, n: 3, fix=fx))
    assert (res.end, res.round) == ("passed", 1)


def test_review_stops_at_limit_instead_of_looping():
    fixes = []
    async def rv(n): return {"n": n}
    async def fx(r, n): fixes.append(n); return "ok"
    res = run(review.review_fix(review=rv, verdict=lambda r, n: "fix", limit=lambda r, n: 3, fix=fx))
    assert res.end == "limit" and res.round == 3 and fixes == [1, 2]


def test_review_failed_turn_is_error_and_fix_handoff_propagates():
    async def none(n): return None
    assert run(review.review_fix(review=none, verdict=lambda r, n: "fix", limit=lambda r, n: 3, fix=None)).end == "error"
    async def rv(n): return {}
    async def fx(r, n): return "handoff"
    assert run(review.review_fix(review=rv, verdict=lambda r, n: "fix", limit=lambda r, n: 3, fix=fx)).end == "handoff"


def test_limit_is_read_every_round():
    lim = {"v": 5}
    async def rv(n): return n
    async def fx(r, n): lim["v"] = 2; return "ok"
    assert run(review.review_fix(review=rv, verdict=lambda r, n: "fix", limit=lambda r, n: lim["v"], fix=fx)).round == 2


def test_blocker_free():
    assert review.blocker_free({"issues": [{"severity": "polish"}]})
    assert not review.blocker_free({"issues": [{"severity": "blocker"}, {"severity": "polish"}]})
    assert review.blocker_free({"pass": True}) and not review.blocker_free({})


def test_shared_items():
    assert review.shared_items({"fixes": [{"status": "shared"}, {"status": "done"}]}) == [{"status": "shared"}]
    assert review.shared_items([{"status": "shared"}]) == [{"status": "shared"}] and review.shared_items(None) == []


# ---- prompts ----
class Perm(str):
    """A stand-in for any variable a prompt reads: a string that also answers [] and .get with more of itself."""
    def __getitem__(self, k): return Perm("x")
    def get(self, k, default=None): return Perm("x")
    def __iter__(self): return iter([Perm("x")])
    def __bool__(self): return True


class Any_(dict):
    def __missing__(self, k): return Perm("x")
    def get(self, k, default=None): return dict.get(self, k, Perm("x"))


@pytest.mark.parametrize("phase", sorted(prompts.PROMPTS))
def test_every_prompt_renders_clean_english(phase):
    text = prompts.PROMPTS[phase](Any_(inputs=["a.mp3"], round=1, quality="fine"))
    assert "<<" not in text, f"{phase}: unfilled placeholder {re.findall('<<[^>]*>>', text)[:3]}"
    assert not re.search(r"[㐀-鿿぀-ヿ]", text), f"{phase}: untranslated text"
    assert len(text) > 200


def test_fix_format_lists_files():
    t = prompts.fix_format("/p", ["plan.json: bad"])
    assert "- plan.json: bad" in t and "/p" in t


# ---- store / config ----
def test_cpu_defaults():
    c = store.make_config()
    assert c["builders"] == 2 and c["maxAgentsGlobal"] == 4


def test_presets_and_clean_rounds():
    assert store.preset_rounds("fast")["finalRounds"] == 1
    assert store.clean_rounds({"castRounds": "3"})["castRounds"] == 3
    with pytest.raises(ValueError):
        store.clean_rounds({"castRounds": "99"})


def test_job_roundtrip_and_atomic_save(tmp_path):
    from src import jobs
    job = jobs.create_job(id="t-1", title="T", agent="claude", brief="hello", reference={"type": "url", "src": "https://x.y/z"})
    assert store.load("t-1")["stage"] == "new" and job["id"] == "t-1"
    store.chat("t-1", "user", "hi")
    assert store.load("t-1")["chat"][-1]["text"] == "hi"
    assert not list(store.dir_of("t-1").glob("job.json.*.tmp"))
    snap = jobs.snapshot("t-1")
    assert snap["job"]["id"] == "t-1" and snap["quality"] in store.QUALITIES and snap["brief"].strip() == "hello"
    assert [x["id"] for x in jobs.list_jobs()] == ["t-1"]


def test_recover_orphans_marks_cut_off_jobs():
    from src import jobs
    jobs.create_job(id="t-2", title="T", agent="claude", brief="", reference={"type": "url", "src": "https://x.y/z"})
    store.set_stage("t-2", "producing")
    assert "t-2" in jobs.recover_orphans()
    j = store.load("t-2")
    assert j["stage"] == "error" and j["failed"] == "producing" and "restart" in j["error"]


def test_set_quality_validates():
    from src import jobs
    jobs.create_job(id="t-3", title="T", agent="claude", brief="", reference={"type": "url", "src": "https://x.y/z"})
    with pytest.raises(ValueError):
        jobs.set_quality("t-3", "ultra")
    assert jobs.set_quality("t-3", "fast") == {"upgrade": False} and store.load("t-3")["quality"] == "fast"


def test_approve_blocked_by_open_inputs():
    from src import jobs
    jobs.create_job(id="t-4", title="T", agent="claude", brief="", reference={"type": "url", "src": "https://x.y/z"})
    (store.dir_of("t-4") / "plan.json").write_text(json.dumps({"required_inputs": [{"id": "lyrics", "kind": "lyrics", "label": "Lyrics"}]}))
    with pytest.raises(jobs.InputsOpen):
        run(jobs.approve("t-4"))
