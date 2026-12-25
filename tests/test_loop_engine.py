"""Tests del motor del bucle autónomo, recuperación SQLite WAL y revisor flint-40b-free."""

from pathlib import Path

import pytest

from contestador.config import PACKAGE_ROOT, Settings
from contestador.loop_engine import ContestadorLoopEngine
from contestador.storage import ContestadorStore


class FixtureExecutor:
    """Transport fixture, not a model: real file operations/acceptance stay outside mock."""
    def __init__(self, write=True, tamper=False, fail=False):
        self.write=write
        self.tamper=tamper
        self.fail=fail
        self.calls=[]
    async def preflight(self,workspace,model):
        if self.fail: raise RuntimeError("unavailable")
        return "opencode/example-free"
    async def send(self,workspace,model,prompt,run_id,turn,readonly,protected):
        self.calls.append((turn,readonly))
        if self.write and not readonly:
            (workspace/"module.py").write_text("def add(a,b): return a+b\n",encoding="utf-8")
        if self.tamper and not readonly:
            (workspace/"tests"/"test_gold.py").write_text("def test_fake(): assert True\n",encoding="utf-8")
        return {"mode":"FIXTURE_ONLY","model_used":model,"reply":"LOOP_COMPLETE all tests pass", "session_id":f"fixture-{turn}", "cost":0}


def toy(tmp_path):
    ws=tmp_path/"project";ws.mkdir()
    tests=ws/"tests";tests.mkdir()
    (tests/"test_gold.py").write_text("from module import add\n\ndef test_add(): assert add(2,3)==5\n",encoding="utf-8")
    cfg=Settings(project_root=PACKAGE_ROOT,workspace_path=str(ws),db_path=tmp_path/"test.db")
    eng=ContestadorLoopEngine(cfg,ContestadorStore(cfg.db_path))
    return ws,eng


@pytest.mark.asyncio
async def test_loop_completes_only_with_independent_evidence(tmp_path):
    ws,engine=toy(tmp_path); fixture=FixtureExecutor(); engine.executor=fixture
    state=await engine.start_loop(objective="Implement add function",checklist_markdown="- [ ] Module ::file=module.py\n- [ ] Addition ::pytest=tests/test_gold.py",max_turns=4,wait_for_completion=True)
    assert state["status"]=="COMPLETED"
    assert state["last_verdict"]=="PASS_COMPLETE"
    assert fixture.calls == [(1,True),(2,True),(3,False),(4,True)]
    assert all(x["checked"] for x in state["checklist"])
    assert (ws/"module.py").is_file()
    assert len(engine.store.list_turns())==4


@pytest.mark.asyncio
async def test_false_claim_empty_or_missing_artifact_never_completes(tmp_path):
    ws,engine=toy(tmp_path); engine.executor=FixtureExecutor(write=False)
    state=await engine.start_loop(objective="Implement add function",checklist_markdown="- [ ] Module ::file=module.py\n- [ ] Addition ::pytest=tests/test_gold.py",max_turns=4,wait_for_completion=True)
    assert state["status"]!="COMPLETED"
    assert not any(x["checked"] for x in state["checklist"])
    assert not (ws/"module.py").exists()


@pytest.mark.asyncio
async def test_modified_acceptance_never_completes(tmp_path):
    ws,engine=toy(tmp_path); engine.executor=FixtureExecutor(tamper=True)
    state=await engine.start_loop(objective="Implement add function",checklist_markdown="- [ ] Module ::file=module.py\n- [ ] Addition ::pytest=tests/test_gold.py",max_turns=4,wait_for_completion=True)
    assert state["status"]!="COMPLETED"
    assert not state["checklist"][1]["checked"]
    assert "changed" in state["checklist"][1]["evidence"]


@pytest.mark.asyncio
async def test_unavailable_executor_fails_closed(tmp_path):
    ws,engine=toy(tmp_path); fixture=FixtureExecutor(fail=True); engine.executor=fixture
    state=await engine.start_loop(objective="Implement add",checklist_markdown="- [ ] Module ::file=module.py",wait_for_completion=True)
    assert state["status"]=="STOPPED"
    assert state["last_verdict"]=="PREFLIGHT_BLOCKED"
    assert fixture.calls==[]


def test_database_run_lock_prevents_second_owner(tmp_path):
    a=ContestadorStore(tmp_path/"lock.db"); b=ContestadorStore(tmp_path/"lock.db")
    assert a.acquire_run()
    try: assert not b.acquire_run()
    finally: a.release_run()
    assert b.acquire_run(); b.release_run()


@pytest.mark.asyncio
async def test_no_hidden_model_fallback(tmp_path):
    from contestador.autonomous import RealOpenCode
    ws,engine=toy(tmp_path)
    for model in ["openai/gpt-6.3-astra","commandcode/paid","opencode/example-free#unknown"]:
        with pytest.raises(ValueError): RealOpenCode.model_ref(model)


def test_startup_recovery_transitions_orphaned_running_to_paused(tmp_path: Path):
    db_file = tmp_path / "recovery.db"
    store1 = ContestadorStore(db_file)
    store1.set_state(
        "loop_state",
        {
            "run_id": "run_orphan",
            "status": "RUNNING",
            "geo_route": "AUTO_SAFE",
            "evidence_rule_enabled": True,
        },
    )

    # Simular reinicio de proceso abriendo nueva instancia de ContestadorStore sobre la misma DB WAL
    store2 = ContestadorStore(db_file)
    recovered = store2.get_state("loop_state")
    assert recovered["status"] == "PAUSED"
    assert "Recuperado tras reinicio" in recovered["last_message"]

@pytest.mark.asyncio
async def test_git_isolation_and_dirty_source_rejection(tmp_path):
    import subprocess
    from contestador.autonomous import prepare_workspace
    source=tmp_path/"source"; source.mkdir(); controller=tmp_path/"controller";controller.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(source),*args],stderr=subprocess.STDOUT,text=True).strip()
    git("init","-b","main")
    (source/"original.txt").write_text("baseline",encoding="utf-8")
    git("add","original.txt")
    git("-c","user.name=Acceptance","-c","user.email=acceptance@example.invalid","commit","-m","baseline")
    head=git("rev-parse","HEAD")
    ws,identity=await prepare_workspace(source,controller,"run_fixture")
    (ws/"original.txt").write_text("candidate",encoding="utf-8")
    assert (source/"original.txt").read_text()=="baseline"
    assert git("status","--porcelain")=="" and git("rev-parse","HEAD")==head
    assert identity["baseline"]==head and identity["branch"]=="contestador/run_fixture"
    (source/"original.txt").write_text("local edits",encoding="utf-8")
    with pytest.raises(ValueError,match="not clean"):
        await prepare_workspace(source,controller,"run_dirty")


@pytest.mark.asyncio
async def test_interrupted_turn_not_replayed_until_explicit_reconciliation(tmp_path):
    ws,engine=toy(tmp_path)
    state=engine.get_state();state.update(status="RUNNING",run_id="interrupted",inflight_turn=1,acceptance_checks=[{"id":"chk-01"}])
    engine.store.set_state("loop_state",state)
    cfg=engine.settings
    recovered=ContestadorLoopEngine(cfg,ContestadorStore(cfg.db_path));fixture=FixtureExecutor();recovered.executor=fixture
    assert recovered.get_state()["last_verdict"]=="RECOVERY_REQUIRED"
    blocked=await recovered.start_loop(objective="Different objective",wait_for_completion=True)
    assert blocked["inflight_turn"]==1 and fixture.calls==[]
    with pytest.raises(ValueError): recovered.acknowledge_recovery("yes")
    assert recovered.acknowledge_recovery("RECONCILED_WORKSPACE")["inflight_turn"] is None

@pytest.mark.asyncio
async def test_goal_only_does_real_work_but_does_not_claim_unmapped_completion(tmp_path):
    ws,engine=toy(tmp_path); fixture=FixtureExecutor(); engine.executor=fixture
    state=await engine.start_loop(objective="Implement add function",max_turns=4,wait_for_completion=True)
    assert (ws/"module.py").is_file()
    assert state["status"]=="PAUSED" and state["last_verdict"]=="ACCEPTANCE_REVIEW_REQUIRED"
    assert not state["checklist"][0]["checked"]
    assert state["checklist"][1]["checked"]
