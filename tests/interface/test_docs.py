"""docs/MCP.md stays truthful: its example envelope validates and its tool table names every tool."""

from __future__ import annotations

import re
from pathlib import Path

from strata.schema import Envelope, FindingCode

DOC = Path(__file__).resolve().parents[2] / "docs" / "MCP.md"


def test_example_envelope_validates():
    text = DOC.read_text()
    blocks = re.findall(r"```json\n(.*?)```", text, re.S)
    example = next(b for b in blocks if '"DECISION_NOT_IN_SYSTEM"' in b)
    env = Envelope.model_validate_json(example)
    f = env.findings[0]
    assert f.code == FindingCode.decision_not_in_system and env.needs_human and env.human_question
    cited = {i for c in (f.expected, f.observed, f.decision) for i in c.evidence_ids}
    assert cited <= {e.id for e in env.evidence}
    assert set(f.action_ids) <= {a.id for a in env.actions}


def test_tool_table_lists_every_tool():
    import anyio
    from mcp.client import Client

    from strata.mcp_server import mcp

    async def names():
        async with Client(mcp) as c:
            return {t.name for t in (await c.list_tools()).tools}

    text = DOC.read_text()
    for name in anyio.run(names):
        assert f"| `{name}` |" in text, name
