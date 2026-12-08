"""A minimal MCP client: list Plumb's tools and call the lead-time forecaster (run inside the plumb env)."""
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(repo: str) -> None:
    params = StdioServerParameters(command="uv", args=["run", "--directory", repo, "plumb", "serve"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("$ tools/list")
            for t in tools.tools:
                print(f"  {t.name}")
            args = {"item": "SWGR-1A 480 V switchgear", "category": "lv_switchgear", "quoted_lead_time": "36-40 weeks after approved submittals"}
            print("\n$ tools/call forecast_lead_time " + json.dumps(args))
            res = await s.call_tool("forecast_lead_time", args)
            d = res.structured_content or json.loads(res.content[0].text)
            q = d["quoted"]
            ref = (d.get("references") or [{}])[0]
            print(json.dumps({
                "p10_weeks": d["p10_weeks"], "p50_weeks": d["p50_weeks"], "p90_weeks": d["p90_weeks"],
                "quoted": {"low_weeks": q["low_weeks"], "high_weeks": q["high_weeks"], "basis": q["basis"]},
                "references": f"{len(d['references'])} published ranges, e.g. {ref.get('publisher')} ({ref.get('as_of')})",
                "confidence": d["confidence"],
                "handoff": {"needs_human": d["handoff"]["needs_human"]},
            }, indent=2))


asyncio.run(main(sys.argv[1]))
