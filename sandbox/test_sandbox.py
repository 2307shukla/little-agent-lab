"""Sandbox tests. Run inside the sandbox image:
    docker run --rm -v "${PWD}/sandbox:/t" -w /t little-agent-lab-sandbox-test python -m pytest -q
"""

import json

import pytest

import runner
import server


@pytest.fixture
def sales_csv(tmp_path, monkeypatch):
    path = tmp_path / "sales.csv"
    path.write_text("region,month,revenue\nNorth,Jan,120\nSouth,Jan,90\nNorth,Feb,150\nSouth,Feb,60\n")
    monkeypatch.setattr(server, "DATA_DIR", str(tmp_path))
    return path


@pytest.mark.parametrize("code", [
    "import os\nresult = os.listdir('/')",
    "from subprocess import run\nresult = 1",
    "result = __import__('os').system('id')",
    "result = open('/etc/passwd').read()",
    "result = eval('1+1')",
    "result = df.__class__.__mro__",
    "result = ().__class__.__bases__[0].__subclasses__()",
    "result = getattr(df, 'to_csv')",
    "df.to_csv('/tmp/x.csv')\nresult = 1",
    "result = pd.read_csv('/etc/passwd')",
    "result = df.query('revenue > 100')",
    "result = '{0.__class__}'.format(df)",
    "result = np.load('/etc/passwd')",
    "class X: pass\nresult = X",
    "global df\nresult = 1",
])
def test_unsafe_code_is_rejected(code):
    with pytest.raises(runner.UnsafeCode):
        runner.check_code(code)


@pytest.mark.parametrize("code", [
    "result = df.groupby('region')['revenue'].sum()",
    "result = df[df['revenue'] > 100]",
    "result = df['revenue'].apply(lambda v: v * 2).max()",
    "result = round(df['revenue'].mean(), 2)",
    "result = pd.to_numeric(df['revenue']).to_list()",
    "def double(x):\n    return x * 2\nresult = double(3)",
])
def test_normal_analysis_is_allowed(code):
    runner.check_code(code)


def test_run_returns_table_and_scalar(sales_csv):
    out = runner.run(str(sales_csv), "result = df.groupby('region')['revenue'].sum()")
    assert out["result"]["kind"] == "table"
    assert ["North", 270] in out["result"]["data"] and ["South", 150] in out["result"]["data"]
    out = runner.run(str(sales_csv), "result = df['revenue'].max()")
    assert out["result"] == {"kind": "value", "data": 150, "text": "150"}


def test_missing_result_is_reported(sales_csv):
    with pytest.raises(runner.UnsafeCode):
        runner.run(str(sales_csv), "x = df['revenue'].sum()")


def test_inspect_describes_columns(sales_csv):
    info = runner.inspect(str(sales_csv))
    assert info["rows"] == 4
    assert [c["name"] for c in info["columns"]] == ["region", "month", "revenue"]
    assert info["columns"][2]["dtype"].startswith("int")


def test_excel_files_are_read(tmp_path):
    import pandas as pd
    path = tmp_path / "data.xlsx"
    pd.DataFrame({"item": ["a", "b"], "qty": [3, 4]}).to_excel(path, index=False, sheet_name="Stock")
    info = runner.inspect(str(path))
    assert info["sheets"] == ["Stock"] and info["rows"] == 2


def test_only_plain_file_names_resolve(sales_csv):
    assert server.resolve("sales.csv") == str(sales_csv)
    for bad in ("../sales.csv", "/etc/passwd", "sub/sales.csv", ".hidden", "", "missing.csv"):
        assert server.resolve(bad) is None


def test_child_process_limits(sales_csv):
    result = server.execute({"action": "run", "path": str(sales_csv), "code": "while True:\n    pass\nresult = 1"})
    assert result["ok"] is False and result["kind"] in {"timeout", "crash"}
    result = server.execute({"action": "run", "path": str(sales_csv),
                             "code": "big = list(range(10**9))\nresult = len(big)"})
    assert result["ok"] is False


def test_end_to_end_through_child_process(sales_csv):
    result = server.execute({"action": "run", "path": str(sales_csv),
                             "code": "result = int(df['revenue'].sum())"})
    assert result["ok"] is True and result["result"]["data"] == 420
    rejected = server.execute({"action": "run", "path": str(sales_csv), "code": "import os\nresult = 1"})
    assert rejected == {"ok": False, "error": rejected["error"], "kind": "rejected"}
    assert json.dumps(rejected)
