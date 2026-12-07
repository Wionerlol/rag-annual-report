"""IV-01: real CUDA and pinned model forwards, not financial accuracy evaluation.

Each role runs in a fresh process. Inputs are synthetic, explicitly not corpus/gold.
No remote inference or model/precision fallback. Downloading weights is allowed.
"""

import argparse
import datetime
import hashlib
import json
import resource
import time
import traceback
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["cuda", "E0", "E1", "E2", "RR1", "RR2", "RR3"])
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    args = parser.parse_args()
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path("evidence/m0") / f"model-{args.role}-{args.device}-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "role": args.role,
        "device": args.device,
        "timestamp": stamp,
        "synthetic": True,
        "status": "running",
        "cases": [],
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "lock_sha256": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
    }
    started = time.perf_counter()
    try:
        import platform
        import sys

        import torch

        result.update(
            torch=torch.__version__,
            cuda_runtime=torch.version.cuda,
            python=platform.python_version(),
            interpreter=sys.executable,
        )
        if args.device == "cuda":
            result.update(
                gpu=torch.cuda.get_device_name(),
                capability=torch.cuda.get_device_capability(),
                compiled_arches=torch.cuda.get_arch_list(),
            )
            torch.cuda.reset_peak_memory_stats()
        torch.manual_seed(17)
        torch.set_num_threads(4)
        if args.role == "cuda":
            a = torch.randn(512, 512)
            expected = a @ a.T
            actual = (a.to(args.device) @ a.T.to(args.device)).cpu()
            torch.testing.assert_close(actual, expected, atol=1e-3, rtol=1e-4)
            result["max_abs_error"] = (actual - expected).abs().max().item()
        else:
            import transformers
            from transformers import (
                AutoModel,
                AutoModelForCausalLM,
                AutoModelForSequenceClassification,
                AutoTokenizer,
            )

            result["transformers"] = transformers.__version__
            config = next(
                r
                for r in json.loads(Path("configs/models-m0.json").read_text())
                if r["role"] == args.role
            )
            result["model"] = config
            repo, revision = config["repo_id"], config["revision"]
            local = Path("models") / args.role / revision
            marker = local / "download-complete.json"
            if marker.exists():
                manifest = json.loads(marker.read_text())
                if manifest["model"] != config:
                    raise ValueError(
                        "download manifest model/revision differs from configured model"
                    )
                for name, expected_hash in manifest["sha256"].items():
                    with (local / name).open("rb") as stream:
                        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_hash:
                            raise ValueError(f"downloaded model file changed: {name}")
            source = str(local) if marker.exists() else repo
            tok = AutoTokenizer.from_pretrained(source, revision=revision, trust_remote_code=False)
            qwen = args.role in ("E2", "RR3")
            if qwen:
                tok.padding_side = "left"
            cls = (
                AutoModelForCausalLM
                if args.role == "RR3"
                else AutoModelForSequenceClassification
                if args.role.startswith("RR")
                else AutoModel
            )
            dtype = torch.float32 if args.device == "cpu" else torch.float16
            result["dtype"] = str(dtype)
            model = (
                cls.from_pretrained(
                    source, revision=revision, torch_dtype=dtype, trust_remote_code=False
                )
                .to(args.device)
                .eval()
            )
            limit = 512 if args.role in ("E0", "RR1") else 1024
            result["tested_length_ceiling"] = limit
            result["maximum_model_context_qualified"] = False
            query = "合成公司营业收入是多少？"
            passage = "这是合成测试句子，营业收入为一百元。"
            for batch, long in [(1, False), (4, False), (1, True)]:
                doc = passage * (200 if long else 1)
                if args.role == "RR3":
                    prefix = (
                        "<|im_start|>system\nJudge whether the Document meets the requirements "
                        "based on the Query and the Instruct provided. Note that the answer "
                        'can only be "yes" or "no".<|im_end|>\n<|im_start|>user\n'
                    )
                    suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
                    pre = tok.encode(prefix, add_special_tokens=False)
                    post = tok.encode(suffix, add_special_tokens=False)
                    content = f"<Instruct>: Retrieve relevant annual report passages\n<Query>: {query}\n<Document>: {doc}"
                    ids = tok.encode(content, add_special_tokens=False)
                    before = len(pre) + len(ids) + len(post)
                    ids = pre + ids[: limit - len(pre) - len(post)] + post
                    inputs = tok.pad(
                        {"input_ids": [ids] * batch}, padding=True, return_tensors="pt"
                    )
                else:
                    text = (
                        "Instruct: Retrieve relevant annual report passages\nQuery: " + doc
                        if args.role == "E2"
                        else doc
                    )
                    if args.role.startswith("RR"):
                        before = len(tok(query, text)["input_ids"])
                        inputs = tok(
                            [query] * batch,
                            [text] * batch,
                            padding=True,
                            truncation=True,
                            max_length=limit,
                            return_tensors="pt",
                        )
                    else:
                        before = len(tok(text)["input_ids"])
                        inputs = tok(
                            [text] * batch,
                            padding=True,
                            truncation=True,
                            max_length=limit,
                            return_tensors="pt",
                        )
                inputs = inputs.to(args.device)
                if args.device == "cuda":
                    torch.cuda.synchronize()
                tick = time.perf_counter()
                with torch.inference_mode():
                    raw = model(**inputs)
                    if args.role == "RR3":
                        selected = raw.logits[
                            :,
                            -1,
                            [tok.convert_tokens_to_ids("no"), tok.convert_tokens_to_ids("yes")],
                        ]
                        values = selected.float().softmax(dim=-1)[:, 1]
                    elif args.role.startswith("RR"):
                        values = raw.logits.float().flatten()
                    else:
                        vectors = raw.last_hidden_state[:, -1 if qwen else 0].float()
                        values = torch.nn.functional.normalize(vectors, dim=1)
                    assert torch.isfinite(values).all(), "nonfinite forward result"
                    if not args.role.startswith("RR"):
                        torch.testing.assert_close(
                            values.norm(dim=1), torch.ones(batch, device=args.device)
                        )
                if args.device == "cuda":
                    torch.cuda.synchronize()
                result["cases"].append(
                    {
                        "batch": batch,
                        "input_tokens_before": before,
                        "input_tokens_after": inputs["input_ids"].shape[1],
                        "truncated": before > limit,
                        "seconds": time.perf_counter() - tick,
                        "output_shape": list(values.shape),
                        "finite": True,
                        "scores": values.tolist() if args.role.startswith("RR") else None,
                    }
                )
        result["status"] = "passed"
    except Exception as exc:  # noqa: BLE001 - preserve qualification failures with nonzero exit
        result.update(status="failed", error=repr(exc), traceback=traceback.format_exc())
    finally:
        result["elapsed_seconds"] = time.perf_counter() - started
        result["max_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if "torch" in locals() and torch.cuda.is_available():
            result["peak_allocated_bytes"] = torch.cuda.max_memory_allocated()
            result["peak_reserved_bytes"] = torch.cuda.max_memory_reserved()
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(
            json.dumps({"path": str(out), "status": result["status"], "error": result.get("error")})
        )
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
