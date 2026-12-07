"""Little Agent Lab SDK: a small Python client for the agents API.

    from little_agent_lab import Client

    lab = Client("http://localhost:8000", api_key="lal_...")   # api_key is optional on this PC
    agent = lab.install("researcher")
    run = lab.invoke(agent["id"], "Summarise our leave policy")
    print(run["output"])

    team = lab.team("Write a product brief", [agent["id"], lab.install("writer")["id"]], require_approval=True)
    if team["status"] == "awaiting_approval":
        team = lab.approve(team["id"])

Only the standard library is needed.
"""

import json
import urllib.error
import urllib.request


class LabError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class Client:
    def __init__(self, base_url: str = "http://localhost:8000", api_key: str | None = None, timeout: float = 600):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("detail", exc.reason)
            except ValueError:
                detail = exc.reason
            raise LabError(exc.code, str(detail)) from None

    # registry and marketplace
    def agents(self) -> list[dict]:
        return self._request("GET", "/agents")

    def marketplace(self) -> list[dict]:
        return self._request("GET", "/agents/marketplace")

    def install(self, template_key: str) -> dict:
        return self._request("POST", f"/agents/marketplace/{template_key}/install")

    def create_agent(self, name: str, system_prompt: str, role: str = "", tools: list[str] | None = None,
                     model: str | None = None, temperature: float = 0.3, reflect: bool = True) -> dict:
        return self._request("POST", "/agents", {"name": name, "role": role, "system_prompt": system_prompt,
                                                 "tools": tools or [], "model": model,
                                                 "temperature": temperature, "reflect": reflect})

    def update_agent(self, agent_id: int, **changes) -> dict:
        return self._request("PATCH", f"/agents/{agent_id}", changes)

    # running
    def invoke(self, agent_id: int, task: str) -> dict:
        return self._request("POST", f"/agents/{agent_id}/invoke", {"task": task})

    def team(self, goal: str, agent_ids: list[int], require_approval: bool = False) -> dict:
        return self._request("POST", "/agents/team", {"goal": goal, "agent_ids": agent_ids,
                                                      "require_approval": require_approval})

    def swarm(self, task: str, agent_ids: list[int]) -> dict:
        return self._request("POST", "/agents/swarm", {"task": task, "agent_ids": agent_ids})

    def research(self, question: str, use_web: bool = True) -> dict:
        return self._request("POST", "/agents/research", {"question": question, "use_web": use_web})

    def approve(self, run_id: str, approved: bool = True, note: str = "") -> dict:
        return self._request("POST", f"/agents/runs/{run_id}/approve", {"approved": approved, "note": note})

    def run_workflow(self, workflow_id: int, text: str) -> dict:
        return self._request("POST", f"/agents/workflows/{workflow_id}/run", {"input": text})

    # observing
    def run(self, run_id: str) -> dict:
        return self._request("GET", f"/agents/runs/{run_id}")

    def runs(self, kind: str | None = None, limit: int = 50) -> list[dict]:
        query = f"?limit={limit}" + (f"&kind={kind}" if kind else "")
        return self._request("GET", "/agents/runs" + query)

    def analytics(self) -> dict:
        return self._request("GET", "/agents/analytics")

    def scorecard(self, agent_id: int) -> dict:
        return self._request("GET", f"/agents/{agent_id}/scorecard")
