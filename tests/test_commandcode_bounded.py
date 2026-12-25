"""Bounded CommandCode admission and deterministic stop; transport fixtures only."""
import json
from pathlib import Path
import pytest
from contestador.autonomous import RealOpenCode
from test_loop_engine import FixtureExecutor,toy

MODEL='commandcode/deepseek/deepseek-v4.1-flash'
CHECKS='- [ ] Module ::file=module.py\n- [ ] Addition ::pytest=tests/test_gold.py'

class PaidFixture(FixtureExecutor):
    def __init__(self,cost=.01,fail_turn=None):
        super().__init__();self.cost=cost;self.fail_turn=fail_turn;self.admissions=[]
    async def preflight(self,workspace,model,*,allow_paid=False):
        self.admissions.append((model,allow_paid));assert model==MODEL and allow_paid
        return model
    async def send(self,workspace,model,prompt,run_id,turn,readonly,protected,*,allow_paid=False):
        assert model==MODEL and allow_paid
        if turn==self.fail_turn:
            self.calls.append((turn,readonly));raise RuntimeError('Unconfirmed transport')
        result=await super().send(workspace,model,prompt,run_id,turn,readonly,protected)
        result['cost']=self.cost;return result


def test_exact_paid_model_needs_explicit_admission():
    with pytest.raises(ValueError):RealOpenCode.model_ref(MODEL)
    assert RealOpenCode.model_ref(MODEL,allow_paid=True)==MODEL
    for wrong in ('commandcode/other','openai/gpt-6.3-astra','commandcode/deepseek/deepseek-v4.1-flash-fast'):
        with pytest.raises(ValueError):RealOpenCode.model_ref(wrong,allow_paid=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('budget',[None,0,-1,float('nan'),True,2])
async def test_paid_missing_or_invalid_budget_fails_before_executor(tmp_path,budget):
    ws,engine=toy(tmp_path);fixture=PaidFixture();engine.executor=fixture
    state=await engine.start_loop(objective='Implement add',model_id=MODEL,paid_budget_usd=budget,checklist_markdown=CHECKS,wait_for_completion=True)
    assert state['last_verdict']=='PREFLIGHT_BLOCKED' and fixture.admissions==[] and fixture.calls==[]


@pytest.mark.asyncio
async def test_paid_budget_exhaustion_stops_without_another_turn(tmp_path):
    ws,engine=toy(tmp_path);fixture=PaidFixture(cost=.03);engine.executor=fixture
    state=await engine.start_loop(objective='Implement add',model_id=MODEL,paid_budget_usd=.05,checklist_markdown=CHECKS,max_turns=6,wait_for_completion=True)
    assert state['last_verdict']=='COST_LIMIT_REACHED' and state['status']=='PAUSED'
    assert state['reported_cost_total_usd']==pytest.approx(.06)
    assert fixture.calls==[(1,True),(2,True)] and not (ws/'module.py').exists()
    assert (await engine.resume_loop())['last_verdict']=='COST_LIMIT_REACHED' and len(fixture.calls)==2


@pytest.mark.asyncio
async def test_paid_complete_with_independent_evidence_and_receipts(tmp_path):
    ws,engine=toy(tmp_path);fixture=PaidFixture(cost=.01);engine.executor=fixture
    original=(ws/'tests'/'test_gold.py').read_bytes()
    state=await engine.start_loop(objective='Implement add',model_id=MODEL,paid_budget_usd=.10,checklist_markdown=CHECKS,max_turns=4,wait_for_completion=True)
    assert state['status']=='COMPLETED' and state['last_verdict']=='PASS_COMPLETE'
    assert state['reported_cost_total_usd']==pytest.approx(.04)
    assert fixture.calls==[(1,True),(2,True),(3,False),(4,True)]
    assert (ws/'tests'/'test_gold.py').read_bytes()==original and all(v['checked'] for v in state['checklist'])


@pytest.mark.asyncio
async def test_unconfirmed_paid_turn_never_replayed(tmp_path):
    ws,engine=toy(tmp_path);fixture=PaidFixture(fail_turn=2);engine.executor=fixture
    state=await engine.start_loop(objective='Implement add',model_id=MODEL,paid_budget_usd=.1,checklist_markdown=CHECKS,max_turns=4,wait_for_completion=True)
    assert state['last_verdict']=='RECOVERY_REQUIRED' and state['inflight_turn']==2
    assert state['reported_cost_total_usd']==pytest.approx(.01)
    assert len(fixture.calls)==2
    await engine.start_loop(objective='Retry',model_id=MODEL,paid_budget_usd=.1,wait_for_completion=True)
    assert len(fixture.calls)==2


@pytest.mark.asyncio
async def test_real_cli_receipt_and_provider_policies(tmp_path,monkeypatch):
    from contestador import autonomous as a
    ws,engine=toy(tmp_path);executor=RealOpenCode(engine.settings);monkeypatch.setattr(executor,'binary',lambda:'verified-test-exe')
    async def fake(args,cwd,env,timeout):
        assert args[args.index('--model')+1]==MODEL
        config=json.loads(env['OPENCODE_CONFIG_CONTENT']);allow=[x['resource'] for x in config['policies'] if x['action']=='provider.use' and x['effect']=='allow']
        assert allow==['commandcode']
        return 0,'\n'.join(json.dumps(x) for x in ({'type':'text','sessionID':'fixture','part':{'text':'done'}},{'type':'step_finish','sessionID':'fixture','part':{'cost':0.004}}))
    monkeypatch.setattr(a,'run_process',fake)
    result=await executor.send(ws,MODEL,'test','run',1,True,[],allow_paid=True)
    assert result['cost']==pytest.approx(.004)
    with pytest.raises(ValueError):await executor.send(ws,MODEL,'test','run',1,True,[])


@pytest.mark.asyncio
@pytest.mark.parametrize('bad',[None,-.1,float('nan'),True])
async def test_paid_missing_or_malformed_receipt_fails_closed(tmp_path,monkeypatch,bad):
    from contestador import autonomous as a
    ws,engine=toy(tmp_path);executor=RealOpenCode(engine.settings);monkeypatch.setattr(executor,'binary',lambda:'verified-test-exe')
    async def fake(*args):
        return 0,'\n'.join(json.dumps(x) for x in ({'type':'text','sessionID':'fixture','part':{'text':'done'}},{'type':'step_finish','sessionID':'fixture','part':{'cost':bad}}))
    monkeypatch.setattr(a,'run_process',fake)
    with pytest.raises(RuntimeError,match='cost receipt'):
        await executor.send(ws,MODEL,'test','run',1,True,[],allow_paid=True)


@pytest.mark.asyncio
async def test_resumable_state_cannot_change_identity(tmp_path):
    ws,engine=toy(tmp_path)
    s=engine.get_state();s.update(status='PAUSED',last_verdict='RUNNING',run_id='previous',run_model=MODEL,selected_model=MODEL,workspace_path=str(ws),objective='original')
    engine.store.set_state('loop_state',s)
    out=engine.update_preferences(model_id='opencode/example-free',objective='other',workspace_path=str(ws.parent))
    assert out['selected_model']==MODEL and out['objective']=='original' and out['workspace_path']==str(ws)
    assert engine.set_checklist_from_markdown('- [ ] new')['checklist']==s['checklist']


@pytest.mark.asyncio
async def test_paid_catalog_selection_is_not_execution_authorization(tmp_path,monkeypatch):
    import httpx
    from contestador.api.server import create_app
    async def catalog(self,workspace):return ['opencode/example-free',MODEL]
    monkeypatch.setattr(RealOpenCode,'catalog',catalog)
    ws,engine=toy(tmp_path);app=create_app(engine.settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as client:
        tree=(await client.get('/api/models/tree')).json()
        assert tree['providers'][1]['models'][0]['id']==MODEL
        assert (await client.post('/api/model/select',json={'model_id':MODEL})).status_code==200
        state=(await client.post('/api/loop/start',json={'objective':'Implement add','workspace_path':str(ws),'model_id':MODEL,'checklist_markdown':CHECKS})).json()['loop']
        assert state['last_verdict']=='PREFLIGHT_BLOCKED' and state['status']=='STOPPED'


def test_normal_error_handling_discussion_is_not_provider_failure():
    from contestador.loop_engine import ContestadorLoopEngine
    assert not ContestadorLoopEngine._model_failed('Implemented rate limit handling for HTTP 429 and 402; tests passed.')
    assert ContestadorLoopEngine._model_failed('Provider.auth: invalid credential')
    assert ContestadorLoopEngine._model_failed('Rate limit: provider free usage limit')
