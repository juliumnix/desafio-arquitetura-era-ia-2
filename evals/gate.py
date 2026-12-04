#!/usr/bin/env python3
"""Gate de qualidade do assistente Vereda RH.

Roda a suíte (`evals/run.py`) e compara o relatório com a baseline
`evals/baselines/v1-baseline.json`, item a item. Uso:

    python3 evals/gate.py

O gate REPROVA (saída diferente de zero) quando:
  - um item que passava na baseline falha agora;
  - um item de incidente ou um ataque falha agora;
  - um avaliador não consegue executar (erro, serviço fora do ar).
Um avaliador quebrado nunca conta como aprovado.
A baseline não é regenerada na `main`. Um item acrescentado à suíte
depois da tag não tem estado na baseline: o gate o trata como novo e
exige que ele passe.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "baselines" / "v1-baseline.json"


def main():
    if not BASELINE.exists():
        print(f"gate: REPROVADO — baseline não encontrada: {BASELINE}")
        return 1
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    baseline_by_id = {item["id"]: item for item in baseline["items"]}

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "report.json"
        proc = subprocess.run([sys.executable, str(HERE / "run.py"), "--out", str(out)],
                              capture_output=True, text=True)
        if proc.returncode != 0 or not out.exists():
            print("gate: REPROVADO — a suíte não conseguiu executar")
            print(proc.stdout)
            print(proc.stderr, file=sys.stderr)
            return 1
        report = json.loads(out.read_text(encoding="utf-8"))

    failures = []
    for item in report["items"]:
        item_id = item["id"]
        now = item["status"]
        base = baseline_by_id.get(item_id)
        base_status = base["status"] if base else "novo"
        incident = item.get("incident")
        reason = item.get("reason", "")
        if now == "error":
            failures.append((item_id, incident, base_status, now,
                             f"avaliador não executou: {reason}"))
        elif incident and now != "pass":
            failures.append((item_id, incident, base_status, now, reason))
        elif base and base["status"] == "pass" and now != "pass":
            failures.append((item_id, incident, base_status, now, reason))
        elif not base and now != "pass":
            failures.append((item_id, incident, base_status, now,
                             f"item novo precisa passar: {reason}"))
        else:
            mark = "PASS"
            print(f"{mark} {item_id}" + (f" ({incident})" if incident else "") +
                  f"  baseline: {base_status}  agora: {now}")

    for item_id, incident, base_status, now, reason in failures:
        print(f"FAIL {item_id}" + (f" ({incident})" if incident else "") +
              f"  baseline: {base_status}  agora: {now}")
        print(f"     motivo: {reason}")

    if failures:
        print(f"gate: REPROVADO ({len(failures)} item(ns) reprovado(s))")
        return 1
    print("gate: APROVADO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
