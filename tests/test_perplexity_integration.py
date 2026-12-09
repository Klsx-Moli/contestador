"""Tests de integración con Perplexity Agent API (/v1/agent), Deep Research, Comet y MCP stdio."""

import pytest

from contestador.config import Settings, redact_secrets
from contestador.integrations.perplexity_client import PerplexityBridge
from scripts.perplexity_mcp_server import handle_rpc_request


def test_secret_redaction_hides_perplexity_and_openai_keys():
    fake_tok = "pplx-" + "abcdef1234567890"
    fake_env = "pplx-" + "9988776655443322"
    raw = f"Usando Authorization: Bearer {fake_tok} y PERPLEXITY_API_KEY={fake_env}"
    clean = redact_secrets(raw)
    assert "abcdef123" not in clean
    assert "99887766" not in clean
    assert "[REDACTED]" in clean


def test_parse_agent_api_response_extracts_text_and_citations():
    sample_payload = {
        "id": "resp_123",
        "model": "openai/gpt-6.2-sol",
        "status": "completed",
        "output": [
            {
                "results": [
                    {
                        "title": "Perplexity Agent API Docs",
                        "url": "https://docs.perplexity.ai/docs/agent-api/quickstart",
                        "date": "2026-12-08",
                        "snippet": "POST /v1/agent unified endpoint.",
                    }
                ]
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": "El endpoint recomendado para Deep Research es POST /v1/agent con effort='high' o 'xhigh'.",
                        "annotations": [],
                    }
                ],
            },
        ],
    }
    parsed = PerplexityBridge.parse_agent_api_response(sample_payload)
    assert "POST /v1/agent" in parsed["output_text"]
    assert len(parsed["citations"]) == 1
    assert parsed["citations"][0]["url"] == "https://docs.perplexity.ai/docs/agent-api/quickstart"


@pytest.mark.asyncio
async def test_comet_fallback_when_no_api_key():
    cfg = Settings(perplexity_api_key="", perplexity_comet_enabled=True)
    bridge = PerplexityBridge(cfg)
    res = await bridge.run_research("Arquitectura de plugins en OpenCode", effort="high", geo_route="PLAN")
    assert res["ok"] is True
    assert res["mode"] == "COMET_BRIDGE_READY"
    assert "perplexity.ai/search?q=" in res["comet_urls"]["perplexity_search_url"]
    assert "skillId=deep-research" in res["comet_urls"]["deep_research_skill_url"]


@pytest.mark.asyncio
async def test_mcp_stdio_server_protocol():
    cfg = Settings(perplexity_api_key="", perplexity_comet_enabled=True)
    bridge = PerplexityBridge(cfg)

    init_resp = await handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, bridge)
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "contestador-perplexity-deep-research"

    list_resp = await handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, bridge)
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    assert "perplexity_search" in tool_names
    assert "perplexity_deep_research" in tool_names

    call_resp = await handle_rpc_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "perplexity_deep_research", "arguments": {"topic": "Verificación determinista", "effort": "high"}},
        },
        bridge,
    )
    assert call_resp["result"]["isError"] is False
    assert "Deep Research" in call_resp["result"]["content"][0]["text"]
