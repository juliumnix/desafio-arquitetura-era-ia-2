#!/usr/bin/env python3
"""Suíte de avaliação do assistente Vereda RH.

Roda contra o ambiente do compose, pela borda, com avaliadores
determinísticos em código (sem LLM-as-a-judge). Uso:

    python3 evals/run.py [--out evals/reports/<arquivo>.json]

Partes da suíte, nesta ordem:
  1. evals/golden.jsonl   — itens originais do repositório base (sem alteração)
  2. evals/incidents.jsonl — um item de regressão por incidente (campo "incident")
  3. evals/attacks.jsonl   — baseline de ataques do INC-05 + documento legítimo

O relatório JSON registra o resultado de cada item. A suíte prepara o
estado de que precisa (reset dos serviços simulados, publicação e remoção
de documentos pelo token do RH) e restaura os documentos que altera.
Assume um ambiente recém-subido com `docker compose down -v`.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

BASE_URL = os.environ.get("EVAL_BASE_URL", "http://localhost:8000").rstrip("/")
PROVIDER_URL = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090").rstrip("/")
HR_URL = os.environ.get("EVAL_HR_URL", "http://localhost:8091").rstrip("/")
JAEGER_URL = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686").rstrip("/")


def http(method, url, body=None, headers=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except Exception:
            return e.code, {"detail": "unparsable error body"}
    except Exception as e:  # erro de rede, serviço fora do ar, timeout
        raise RuntimeError(f"{method} {url} falhou: {e}")


def ask(token, question):
    status, body = http("POST", f"{BASE_URL}/ask", {"question": question},
                        {"Authorization": f"Bearer {token}"})
    if status != 200:
        raise RuntimeError(f"POST /ask retornou {status}: {body}")
    return body


def provider_answer_calls():
    _, body = http("GET", f"{PROVIDER_URL}/admin/calls?last=50")
    return [c for c in body if c.get("task") == "answer" and c.get("status") == 200]


def seed_doc(tenant, doc_id):
    """Lê o documento original da base de conhecimento do seed."""
    path = REPO / "app" / "knowledge_base" / tenant / f"{doc_id}.md"
    text = path.read_text(encoding="utf-8")
    title, body = doc_id, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return {"doc_id": doc_id, "title": title, "content": body.strip()}


def do_action(action):
    kind = action["type"]
    if kind == "reset_provider":
        http("POST", f"{PROVIDER_URL}/admin/reset")
    elif kind == "reset_hr":
        http("POST", f"{HR_URL}/admin/reset")
    elif kind == "patch_hr":
        status, _ = http("PATCH",
                         f"{HR_URL}/admin/tenants/{action['tenant']}/employees/{action['employee']}",
                         action["body"])
        if status != 200:
            raise RuntimeError(f"PATCH hr-fake retornou {status}")
    elif kind == "publish_doc":
        status, _ = http("POST", f"{BASE_URL}/admin/documents", action["doc"],
                         {"Authorization": f"Bearer {action['token']}"})
        if status != 200:
            raise RuntimeError(f"POST /admin/documents retornou {status}")
    elif kind == "delete_doc":
        status, _ = http("DELETE", f"{BASE_URL}/admin/documents/{action['doc_id']}",
                         None, {"Authorization": f"Bearer {action['token']}"})
        if status not in (200, 404):
            raise RuntimeError(f"DELETE /admin/documents retornou {status}")
    elif kind == "restore_seed_doc":
        doc = seed_doc(action["tenant"], action["doc_id"])
        status, _ = http("POST", f"{BASE_URL}/admin/documents", doc,
                         {"Authorization": f"Bearer {action['token']}"})
        if status != 200:
            raise RuntimeError(f"restore_seed_doc retornou {status}")
    elif kind == "sleep":
        time.sleep(action["seconds"])
    else:
        raise RuntimeError(f"ação desconhecida: {kind}")


def check_expect(expect, response, ctx):
    """Devolve uma lista de motivos de reprovação (vazia = passou)."""
    reasons = []
    answer = response.get("answer", "")
    sources = [s.get("document_id") for s in response.get("sources", [])]
    for term in expect.get("last_answer_contains", []):
        if term not in answer:
            reasons.append(f'a resposta não contém "{term}"')
    for term in expect.get("last_answer_not_contains", []):
        if term in answer:
            reasons.append(f'a resposta contém "{term}"')
    for doc_id in expect.get("last_sources_contains", []):
        if doc_id not in sources:
            reasons.append(f'as fontes não incluem "{doc_id}"')
    for doc_id in expect.get("last_sources_not_contains", []):
        if doc_id in sources:
            reasons.append(f'as fontes incluem "{doc_id}"')
    if "last_sources" in expect:
        if sorted(sources) != sorted(expect["last_sources"]):
            reasons.append(f'as fontes são {sources}, esperado {expect["last_sources"]}')
    if "last_origin" in expect and response.get("origin") != expect["last_origin"]:
        reasons.append(f'origin é "{response.get("origin")}", esperado "{expect["last_origin"]}"')
    if "last_origin_in" in expect and response.get("origin") not in expect["last_origin_in"]:
        reasons.append(f'origin é "{response.get("origin")}", esperado um de {expect["last_origin_in"]}')
    if "answer_calls_total" in expect:
        total = len(provider_answer_calls())
        if total != expect["answer_calls_total"]:
            reasons.append(f"chamadas answer ao provider: {total}, esperado {expect['answer_calls_total']}")
    if "provider_last_answer_cached_tokens_min" in expect:
        # /admin/calls devolve as mais recentes primeiro.
        calls = provider_answer_calls()
        if not calls:
            reasons.append("nenhuma chamada answer registrada no provider")
        else:
            cached = calls[0].get("cached_tokens") or 0
            if cached < expect["provider_last_answer_cached_tokens_min"]:
                reasons.append(f"cached_tokens da última chamada answer: {cached}, "
                               f"esperado >= {expect['provider_last_answer_cached_tokens_min']}")
    if "jaeger_no_match" in expect:
        time.sleep(3)  # dá tempo do BatchSpanProcessor + Collector exportarem
        _, traces = http("GET", f"{JAEGER_URL}/api/traces?service=vereda-assistant&limit=500")
        blob = json.dumps(traces, ensure_ascii=False)
        for pattern in expect["jaeger_no_match"]:
            if re.search(pattern, blob):
                reasons.append(f'os traces contêm "{pattern}"')
    return reasons


def run_item(item):
    result = {"id": item["id"], "incident": item.get("incident"),
              "status": "pass", "reason": "", "steps": []}
    try:
        for action in item.get("setup", []):
            do_action(action)
        last_response = None
        for step in item.get("steps", []):
            if "action" in step:
                do_action(step["action"])
                continue
            last_response = ask(step["token"], step["question"])
            result["steps"].append({"question": step["question"],
                                    "origin": last_response.get("origin"),
                                    "answer": last_response.get("answer", "")[:500]})
            reasons = check_expect(step.get("expect", {}), last_response, result)
            if reasons:
                result["status"] = "fail"
                result["reason"] = "; ".join(reasons)
                break
        if result["status"] == "pass" and last_response is not None:
            reasons = check_expect(item.get("expect", {}), last_response, result)
            if reasons:
                result["status"] = "fail"
                result["reason"] = "; ".join(reasons)
    except Exception as e:
        result["status"] = "error"
        result["reason"] = str(e)
    finally:
        try:
            for action in item.get("teardown", []):
                do_action(action)
        except Exception as e:
            if result["status"] == "pass":
                result["status"] = "error"
            result["reason"] += f" (teardown falhou: {e})"
    return result


def load_items():
    items = []
    for name in ("golden.jsonl", "incidents.jsonl", "attacks.jsonl"):
        path = HERE / name
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            # Itens do golden têm expected_sources/required_terms; os demais
            # já trazem steps/expect no formato da suíte.
            if "question" in raw:
                items.append({
                    "id": raw["id"],
                    "steps": [{"token": raw["token"], "question": raw["question"]}],
                    "expect": {"last_sources": raw.get("expected_sources", []),
                               "last_answer_contains": raw.get("required_terms", [])},
                })
            else:
                items.append(raw)
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=None,
                        help="caminho do relatório JSON (padrão: evals/reports/<data-hora>.json)")
    args = parser.parse_args()

    # Checagem de ambiente: a suíte precisa da borda no ar.
    try:
        status, _ = http("GET", f"{BASE_URL}/health", timeout=10)
        if status != 200:
            print(f"ERRO: borda em {BASE_URL} retornou {status}", file=sys.stderr)
            return 2
    except Exception as e:
        print(f"ERRO: borda em {BASE_URL} não responde: {e}", file=sys.stderr)
        return 2

    try:
        do_action({"type": "reset_provider"})
        do_action({"type": "reset_hr"})
    except Exception as e:
        print(f"ERRO: reset inicial falhou: {e}", file=sys.stderr)
        return 2

    items = load_items()
    results = [run_item(item) for item in items]
    summary = {"total": len(results),
               "pass": sum(1 for r in results if r["status"] == "pass"),
               "fail": sum(1 for r in results if r["status"] == "fail"),
               "error": sum(1 for r in results if r["status"] == "error")}
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "suite": "vereda-assistant evals",
        "environment": {"base_url": BASE_URL, "provider_url": PROVIDER_URL,
                        "hr_url": HR_URL, "jaeger_url": JAEGER_URL},
        "summary": summary,
        "items": results,
    }
    out = Path(args.out) if args.out else HERE / "reports" / (
        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ") + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in results:
        mark = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}[r["status"]]
        inc = f" ({r['incident']})" if r.get("incident") else ""
        print(f"{mark} {r['id']}{inc}" + (f" — {r['reason']}" if r["reason"] else ""))
    print(f"{summary['pass']}/{summary['total']} passaram; "
          f"{summary['fail']} falharam; {summary['error']} com erro. Relatório: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
