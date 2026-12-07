"""Synthetic contract tests; real GPU execution is a separate M0 qualification."""

import json

import pytest

from scripts import resource_coordination_real as probe


def test_existing_resident_model_aborts_without_unload_or_children(tmp_path, monkeypatch):
    calls = []

    def request(route, body, windows, timeout):
        calls.append(route)
        return {"models": [{"name": "user-model"}]}

    monkeypatch.setattr(probe, "request", request)
    monkeypatch.setattr(
        probe, "unload", lambda *args: pytest.fail("must not unload unrelated model")
    )
    monkeypatch.setattr(
        probe.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("no children on busy service"),
    )
    result = probe.run(tmp_path / "run", tmp_path / "lock", "test-model", True, 5)
    assert result["status"] == "failed"
    assert result["child_exit_codes"] == []
    assert calls == ["/api/ps"]


def test_torch_worker_refuses_busy_before_import_or_gpu_work(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "request", lambda *args: {"models": [{"name": "test-model"}]})
    monkeypatch.setattr(probe, "gpu_observation", lambda: {"exit_code": 0, "csv": "1000,16000,0"})
    monkeypatch.setattr(
        probe, "torch_workload", lambda: pytest.fail("busy refusal precedes Torch work")
    )
    monkeypatch.setattr(probe, "unload", lambda *args: pytest.fail("Torch never unloads models"))
    assert probe.worker("torch-negative", tmp_path, tmp_path / "gpu.lock", "test-model", True) == 3
    result = json.loads((tmp_path / "torch-negative.json").read_text())
    assert result["status"] == "refused_busy"
    assert "workload" not in result and result["exit_code"] == 3


def test_empty_service_allows_torch_workload_under_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "request", lambda *args: {"models": []})
    monkeypatch.setattr(probe, "gpu_observation", lambda: {"exit_code": 0, "csv": "0,16000,0"})
    monkeypatch.setattr(probe, "torch_workload", lambda: {"finite": True, "synthetic_mock": True})
    assert probe.worker("torch", tmp_path, tmp_path / "gpu.lock", "test-model", True) == 0
    result = json.loads((tmp_path / "torch.json").read_text())
    assert result["ollama_empty_at_gpu_entry"] and result["workload"]["finite"]
    assert result["requested"] <= result["entered"] <= result["left"]


def test_load_does_not_claim_ownership_when_initial_service_busy(monkeypatch):
    monkeypatch.setattr(probe, "request", lambda *args: {"models": [{"name": "user-model"}]})
    with pytest.raises(probe.ExternalBusy):
        probe.load_own_model("test-model", True, lambda: pytest.fail("ownership must not start"))


def test_failed_owned_inference_unloads_only_this_runs_model(tmp_path, monkeypatch):
    calls = []

    def request(route, body, windows, timeout):
        calls.append((route, body))
        if route == "/api/chat":
            raise RuntimeError("synthetic inference failure")
        if len(calls) == 1:
            return {"models": []}
        return {"models": [{"name": "test-model"}, {"name": "another-user-model"}]}

    unloaded = []
    monkeypatch.setattr(probe, "request", request)
    monkeypatch.setattr(
        probe,
        "unload",
        lambda model, windows: (
            unloaded.append(model) or {"models": [{"name": "another-user-model"}]}
        ),
    )
    monkeypatch.setattr(probe, "gpu_observation", lambda: {"exit_code": 0, "csv": ""})
    assert probe.worker("ollama", tmp_path, tmp_path / "gpu.lock", "test-model", True) == 1
    assert unloaded == ["test-model"]
    row = json.loads((tmp_path / "ollama.json").read_text())
    assert row["owns_model_request"] and row["status"] == "failed"


def test_child_cleanup_escalates_timeout_and_continues_after_failure():
    class Child:
        def __init__(self, kill_fails=False):
            self.calls = []
            self.kill_fails = kill_fails

        def poll(self):
            return None

        def terminate(self):
            self.calls.append("terminate")

        def wait(self, timeout):
            self.calls.append("wait")
            if "kill" not in self.calls:
                raise probe.subprocess.TimeoutExpired("synthetic child", timeout)
            return -9

        def kill(self):
            self.calls.append("kill")
            if self.kill_fails:
                raise OSError("synthetic kill failure")

    broken, normal = Child(kill_fails=True), Child()
    errors = probe.stop_children([broken, normal])
    assert len(errors) == 1 and errors[0]["child_index"] == 0
    assert normal.calls == ["terminate", "wait", "kill", "wait"]
