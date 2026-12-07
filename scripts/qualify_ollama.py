"""IV-02 local installed Ollama probe, never starts/changes the service.

Use --windows to reach Windows localhost through curl.exe without changing bind
addresses. Generation uses synthetic data only; keep_alive=0 unloads this test model.
"""

import argparse
import datetime
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path


def request(route, body, windows, timeout=300):
    executable = "/mnt/c/Windows/System32/curl.exe" if windows else "curl"
    with tempfile.TemporaryDirectory(prefix="rar-ollama-") as temp:
        bodyfile = Path(temp) / "request.json"
        command = [
            executable,
            "--silent",
            "--show-error",
            "--fail-with-body",
            "--max-time",
            str(timeout),
            "http://127.0.0.1:11434" + route,
        ]
        if body is not None:
            bodyfile.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            location = str(bodyfile)
            if windows:
                location = subprocess.check_output(["wslpath", "-w", location], text=True).strip()
            command += ["-H", "Content-Type: application/json", "--data-binary", "@" + location]
        run = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout + 15, check=False
        )
        if run.returncode:
            raise RuntimeError(f"curl exit {run.returncode}: {run.stderr} {run.stdout[:500]}")
        return json.loads(run.stdout)


def unload(model, windows):
    request("/api/generate", {"model": model, "keep_alive": 0}, windows, 30)
    for _ in range(20):
        state = request("/api/ps", None, windows, 10)
        if not any(m["name"] == model for m in state["models"]):
            return state
        time.sleep(0.5)
    raise RuntimeError("test model still resident after explicit unload")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--metadata-only", action="store_true")
    args = parser.parse_args()
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    record = {
        "timestamp": stamp,
        "transport": "windows-curl" if args.windows else "wsl-curl",
        "model": args.model,
        "synthetic": True,
        "cases": [],
        "status": "running",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    try:
        record["version"] = request("/api/version", None, args.windows, 10)
        record["tags"] = request("/api/tags", None, args.windows, 10)
        assert any(m["name"] == args.model for m in record["tags"]["models"]), "model not installed"
        show = request("/api/show", {"model": args.model}, args.windows, 15)
        record["model_metadata"] = {
            key: show.get(key) for key in ["details", "model_info", "capabilities", "parameters"]
        }
        record["license_sha256"] = hashlib.sha256(show.get("license", "").encode()).hexdigest()
        if not args.metadata_only:
            initial = request("/api/ps", None, args.windows, 10)
            if initial["models"]:
                raise RuntimeError(
                    "existing loaded model detected; refusing to disturb its session"
                )
            schema = {
                "type": "object",
                "properties": {"marker": {"type": "string"}},
                "required": ["marker"],
                "additionalProperties": False,
            }
            for context, repeats in [(8192, 180), (16384, 360)]:
                prompt = (
                    "这是合成兼容性测试。请保留标记 M0_TOKEN_7913。\n"
                    + "以下是无关填充文字，不是公司年报，也不是财务事实。\n" * repeats
                    + "返回JSON对象，marker填写开头标记。"
                )
                body = {
                    "model": args.model,
                    "stream": False,
                    "think": False,
                    "keep_alive": "2m",
                    "format": schema,
                    "options": {"num_ctx": context, "temperature": 0, "num_predict": 128},
                    "messages": [{"role": "user", "content": prompt}],
                }
                tick = time.perf_counter()
                response = request("/api/chat", body, args.windows)
                parsed = json.loads(response["message"]["content"])
                resident = request("/api/ps", None, args.windows, 10)
                active = next((m for m in resident["models"] if m["name"] == args.model), {})
                after = unload(args.model, args.windows)
                record["cases"].append(
                    {
                        "kind": "json_context",
                        "num_ctx": context,
                        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                        "passed": parsed == {"marker": "M0_TOKEN_7913"}
                        and active.get("context_length") == context
                        and active.get("size_vram", 0) > 0,
                        "resident_configuration": active,
                        "unloaded_after": after,
                        "full_window_coverage_claimed": False,
                        "seconds": time.perf_counter() - tick,
                        "response": response,
                    }
                )
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": "record_marker",
                        "description": "Return the specified synthetic marker for a compatibility test.",
                        "parameters": {
                            "type": "object",
                            "properties": {"marker": {"type": "string"}},
                            "required": ["marker"],
                        },
                    },
                }
            ]
            response = request(
                "/api/chat",
                {
                    "model": args.model,
                    "stream": False,
                    "think": False,
                    "keep_alive": 0,
                    "options": {"num_ctx": 8192, "num_predict": 256},
                    "tools": tools,
                    "messages": [
                        {"role": "user", "content": "Call record_marker with marker M0_TOKEN_7913."}
                    ],
                },
                args.windows,
            )
            calls = response["message"].get("tool_calls", [])
            valid = (
                len(calls) == 1
                and calls[0]["function"]["name"] == "record_marker"
                and (calls[0]["function"]["arguments"] == {"marker": "M0_TOKEN_7913"})
            )
            record["cases"].append(
                {
                    "kind": "tool_parameter_generation",
                    "passed": valid,
                    "response": response,
                    "external_side_effects": False,
                }
            )
            if valid:
                # A fixed, validated test operation; no generated code or external effect.
                followup = request(
                    "/api/chat",
                    {
                        "model": args.model,
                        "stream": False,
                        "think": False,
                        "keep_alive": 0,
                        "format": schema,
                        "options": {"num_ctx": 8192, "num_predict": 128},
                        "messages": [
                            {
                                "role": "user",
                                "content": "Call record_marker with marker M0_TOKEN_7913, then return its marker as JSON.",
                            },
                            response["message"],
                            {
                                "role": "tool",
                                "tool_name": "record_marker",
                                "content": json.dumps({"marker": "M0_TOKEN_7913"}),
                            },
                        ],
                    },
                    args.windows,
                )
                record["cases"].append(
                    {
                        "kind": "validated_tool_result_roundtrip",
                        "passed": json.loads(followup["message"]["content"])
                        == {"marker": "M0_TOKEN_7913"},
                        "response": followup,
                    }
                )
            record["loaded_after"] = request("/api/ps", None, args.windows, 10)
        record["status"] = "passed" if all(c["passed"] for c in record["cases"]) else "failed"
        record["scope"] = "metadata_only" if args.metadata_only else "synthetic local model smoke"
    except Exception as exc:  # noqa: BLE001 - preserve qualification failures with nonzero exit
        record.update(status="failed", error=repr(exc))
    out = Path("evidence/m0") / f"ollama-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"path": str(out), "status": record["status"], "error": record.get("error")}))
    return 0 if record["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
