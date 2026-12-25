import json
import sqlite3

import pytest

from contestador.storage import ContestadorStore
from contestador.loop_engine import ContestadorLoopEngine
from test_loop_engine import toy
from test_commandcode_bounded import PaidFixture, MODEL, CHECKS

SAMPLE = 'Documentation TOKEN="fictional placeholder" and PASSWORD=\'fake secret\', path C:\\tmp\\file, ñ\nnext'

def corrupt(store, raw='{"broken":'):
    with sqlite3.connect(store.db_path) as c:
        c.execute("UPDATE kv_state SET value_json=? WHERE key='loop_state'", (raw,))
    return raw

def raw_state(store):
    with sqlite3.connect(store.db_path) as c:
        return c.execute("SELECT value_json FROM kv_state WHERE key='loop_state'").fetchone()[0]

def test_structured_json_roundtrip_and_redaction(tmp_path):
    store = ContestadorStore(tmp_path/'state.db')
    payload = {"run_id":"run_fixture","receipt":{"cost":0.012, "count":2},
               "last_reply": SAMPLE, "nested": [{"api_key":"fictional-key", "ok":True}, None]}
    store.set_state("example", payload)
    value = store.get_state("example")
    assert value["run_id"] == payload["run_id"]
    assert value["receipt"] == payload["receipt"]
    assert "fictional placeholder" not in value["last_reply"]
    assert "fake secret" not in value["last_reply"]
    assert "path C:\\tmp\\file, ñ\nnext" in value["last_reply"]
    assert value["nested"] == [{"api_key":"[REDACTED]", "ok":True}, None]
    store.add_review("run_fixture",1,"judge","PASS","GREEN",1,0,0,SAMPLE,payload)
    store.add_research("query","mode","effort","status","model",SAMPLE,[payload])
    store.log_event("TEST","message",payload)
    assert store.list_reviews()[0]["details"] == value
    assert store.list_research()[0]["citations"] == [value]
    assert store.list_events()[0]["payload"] == value

@pytest.mark.asyncio
async def test_corrupt_state_never_dispatch_or_overwrite(tmp_path):
    ws,engine = toy(tmp_path)
    raw = corrupt(engine.store)
    reopened = ContestadorLoopEngine(engine.settings, ContestadorStore(engine.settings.db_path))
    executor=PaidFixture(); reopened.executor=executor
    state=reopened.get_state()
    assert state["status"]=="RECOVERY_REQUIRED"
    assert state["last_verdict"]=="STATE_CORRUPT"
    assert state["reported_cost_total_usd"] is None
    state=await reopened.start_loop(objective="Do work",model_id=MODEL,paid_budget_usd=.1,wait_for_completion=True)
    assert state["last_verdict"]=="STATE_CORRUPT"
    assert (await reopened.resume_loop())["last_verdict"]=="STATE_CORRUPT"
    assert (await reopened.stop_loop())["last_verdict"]=="STATE_CORRUPT"
    assert reopened.update_preferences(objective="replacement")["last_verdict"]=="STATE_CORRUPT"
    with pytest.raises(ValueError):
        reopened.acknowledge_recovery("RECONCILED_WORKSPACE")
    assert executor.calls == [] and executor.admissions == []
    assert raw_state(reopened.store)==raw

@pytest.mark.asyncio
async def test_quoted_model_reply_survives_autonomous_paid_lifecycle(tmp_path):
    ws,engine=toy(tmp_path)
    class Quoting(PaidFixture):
        async def send(self,*args,**kwargs):
            result=await super().send(*args,**kwargs)
            result["reply"]=SAMPLE
            return result
    executor=Quoting(cost=.01); engine.executor=executor
    state=await engine.start_loop(objective="Implement add",model_id=MODEL,paid_budget_usd=.1,
                                  checklist_markdown=CHECKS,max_turns=4,wait_for_completion=True)
    assert state["status"]=="COMPLETED" and state["last_verdict"]=="PASS_COMPLETE"
    assert state["reported_cost_total_usd"]==pytest.approx(.04)
    assert len(executor.calls)==4
    assert len(engine.store.list_turns())==4
    assert len(engine.store.list_reviews())==4
    persisted=ContestadorLoopEngine(engine.settings,ContestadorStore(engine.settings.db_path)).get_state()
    assert persisted["last_transport_receipt"]["turn"]==4
    assert persisted["reported_cost_total_usd"]==pytest.approx(.04)
    assert persisted["status"]=="COMPLETED"
    assert "fictional placeholder" not in persisted["last_reply"]


@pytest.mark.asyncio
async def test_receipt_survives_state_corruption_between_transport_and_commit(tmp_path):
    ws,engine=toy(tmp_path)
    class Corrupting(PaidFixture):
        async def send(self,*args,**kwargs):
            result=await super().send(*args,**kwargs)
            corrupt(engine.store)
            return result
    executor=Corrupting(cost=.013);engine.executor=executor
    state=await engine.start_loop(objective="Implement add",model_id=MODEL,paid_budget_usd=.1,
                                  checklist_markdown=CHECKS,max_turns=4,wait_for_completion=True)
    assert state["last_verdict"]=="STATE_CORRUPT"
    ledger=engine.store.list_transport_receipts()
    assert len(ledger)==1 and ledger[0]["cost"]==pytest.approx(.013)
    assert ledger[0]["turn_number"]==1 and ledger[0]["session_id"]=="fixture-1"
    assert executor.calls==[(1,True)]
    reopened=ContestadorLoopEngine(engine.settings,ContestadorStore(engine.settings.db_path))
    reopened.executor=executor
    assert (await reopened.start_loop(objective="Again",wait_for_completion=True))["last_verdict"]=="STATE_CORRUPT"
    assert len(executor.calls)==1 and reopened.store.list_transport_receipts()==ledger

@pytest.mark.parametrize("bad",['null','[]','{}','{"status":"IDLE","status":"RUNNING"}','{"status":"IDLE","price":1e309}'])
def test_invalid_shape_and_nonfinite_quarantined(tmp_path,bad):
    ws,eng=toy(tmp_path)
    corrupt(eng.store,bad)
    assert eng.get_state()["last_verdict"]=="STATE_CORRUPT"
    assert raw_state(eng.store)==bad

@pytest.mark.asyncio
async def test_missing_state_with_receipt_history_cannot_be_reinitialized(tmp_path):
    ws,eng=toy(tmp_path)
    eng.store.record_transport_receipt("old",1,{"mode":"FIXTURE_ONLY","model_used":MODEL,"session_id":"fixture", "cost":.01})
    with sqlite3.connect(eng.store.db_path) as c:
        c.execute("DELETE FROM kv_state WHERE key='loop_state'")
    new=ContestadorLoopEngine(eng.settings,ContestadorStore(eng.settings.db_path))
    assert new.get_state()["last_verdict"]=="STATE_CORRUPT"
    assert len(new.store.list_transport_receipts())==1

@pytest.mark.asyncio
async def test_api_exposes_state_corruption_without_fake_idle(tmp_path):
    import httpx
    from contestador.api.server import create_app
    ws,eng=toy(tmp_path)
    corrupt(eng.store)
    app=create_app(eng.settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as client:
        state=(await client.get('/api/state')).json()['loop']
        assert state['last_verdict']=='STATE_CORRUPT' and state['reported_cost_total_usd'] is None
        response=(await client.post('/api/loop/start',json={'objective':'Do work','workspace_path':str(ws)})).json()
        assert response['ok'] is False
        assert response['loop']['last_verdict']=='STATE_CORRUPT'
        assert (await client.post('/api/loop/reconcile',json={'confirmation':'RECONCILED_WORKSPACE'})).status_code==409

