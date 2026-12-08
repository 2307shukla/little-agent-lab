#!/usr/bin/env python3
"""Little Agent Lab command-line tool (standard library only).

    export LAL_URL=https://your-host/api  LAL_API_KEY=lal_...
    python lal_cli.py agents                      # list agents
    python lal_cli.py run 3 "Summarise our refund policy"
    python lal_cli.py stream 3 "Plan a product launch"
    python lal_cli.py chat agent:3 "hello"        # OpenAI-compatible endpoint
    python lal_cli.py workflow 2 "input text"
    python lal_cli.py search "refund window" --mode graph
    python lal_cli.py overview | flags | runs | backup > backup.json
    python lal_cli.py flag semantic_cache off
    python lal_cli.py export 2 langgraph > flow.py
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.getenv("LAL_URL", "http://localhost:8000").rstrip("/")
KEY = os.getenv("LAL_API_KEY", "")


def request(path: str, method: str = "GET", body=None, raw: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if KEY:
        headers["X-API-Key"] = KEY
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=600) as response:
            if raw:
                return response
            text = response.read().decode()
            return json.loads(text) if text and "json" in response.headers.get("content-type", "") else text
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:500]
        sys.exit(f"Error {exc.code}: {detail}")


def show(value) -> None:
    print(value if isinstance(value, str) else json.dumps(value, indent=2, default=str))


def main() -> None:
    parser = argparse.ArgumentParser(prog="lal", description="Little Agent Lab CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("agents")
    sub.add_parser("runs")
    sub.add_parser("overview")
    sub.add_parser("flags")
    sub.add_parser("backup")
    p = sub.add_parser("run"); p.add_argument("agent_id", type=int); p.add_argument("task")
    p = sub.add_parser("stream"); p.add_argument("agent_id", type=int); p.add_argument("task")
    p = sub.add_parser("chat"); p.add_argument("model"); p.add_argument("message")
    p = sub.add_parser("workflow"); p.add_argument("workflow_id", type=int); p.add_argument("input")
    p = sub.add_parser("search"); p.add_argument("query"); p.add_argument("--mode", default="hybrid")
    p = sub.add_parser("flag"); p.add_argument("key"); p.add_argument("state", choices=["on", "off"])
    p = sub.add_parser("export"); p.add_argument("workflow_id", type=int); p.add_argument("framework", choices=["langgraph", "crewai"])
    p = sub.add_parser("trace"); p.add_argument("run_id")
    args = parser.parse_args()

    if args.cmd == "agents":
        for a in request("/agents"):
            print(f"{a['id']:>4}  {a['name']:<30} v{a['version']}  tools: {', '.join(a['tools']) or '-'}")
    elif args.cmd == "runs":
        for r in request("/agents/runs")[:30]:
            print(f"{r['id'][:8]}  {r['status']:<18} {r['kind']:<10} {(r.get('goal') or '')[:60]}")
    elif args.cmd in ("overview", "flags", "backup"):
        show(request(f"/platform/{args.cmd}"))
    elif args.cmd == "run":
        run = request(f"/agents/{args.agent_id}/invoke", "POST", {"task": args.task})
        print(run.get("output") or run.get("error"))
    elif args.cmd == "stream":
        response = request(f"/platform/agents/{args.agent_id}/stream", "POST", {"task": args.task}, raw=True)
        event = ""
        for line in response:
            line = line.decode().rstrip("\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "tool":
                    print(f"  tool {data['tool']}({data['input'][:60]}) -> {data['output'][:120]}")
                elif event == "final":
                    print(data["output"])
                elif event == "error":
                    print("error:", data["error"])
    elif args.cmd == "chat":
        reply = request("/v1/chat/completions", "POST", {"model": args.model, "messages": [{"role": "user", "content": args.message}]})
        print(reply["choices"][0]["message"]["content"])
    elif args.cmd == "workflow":
        run = request(f"/agents/workflows/{args.workflow_id}/run", "POST", {"input": args.input})
        print(run.get("output") or f"Status: {run['status']}")
    elif args.cmd == "search":
        for r in request(f"/platform/search?q={urllib.parse.quote(args.query)}&mode={args.mode}")["results"]:
            print(f"- {r.get('title') or r.get('source')}: {r['text'][:200]}")
    elif args.cmd == "flag":
        show(request(f"/platform/flags/{args.key}", "PUT", {"enabled": args.state == "on"}))
    elif args.cmd == "export":
        print(request(f"/platform/workflows/{args.workflow_id}/export/{args.framework}"))
    elif args.cmd == "trace":
        show(request(f"/platform/traces/{args.run_id}"))


if __name__ == "__main__":
    main()
