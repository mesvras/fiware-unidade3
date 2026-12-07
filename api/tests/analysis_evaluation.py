"""Reproducible quality cases for the historical LLM analysis.

Run ``python -m tests.analysis_evaluation --live`` with ANALYSIS_LLM_* set to
evaluate a real provider. Without --live, reference and counterexample answers
exercise the deterministic evaluator without spending tokens.
"""

import argparse
import asyncio
import json
import os
import re
from datetime import datetime, timezone
from itertools import combinations
from types import SimpleNamespace

from app.analysis import summarize
from app.analysis_llm import analyze
from app.errors import ApiError

CAVEATS = ["Medições de sonda são estimativas, não laudos oficiais.",
           "A ausência de registros não prova continuidade nem qualidade da água.",
           "Intervalos sem registro não demonstram falha de sensor nem explicam sua causa."]
NUMBER = re.compile(r"(?<![\w])\d+(?:[.,]\d+)?(?![\w])")
OFFICIAL_STATUS = re.compile(r"\b(?:própri[ao]s?|imprópri[ao]s?)\b", re.IGNORECASE)
OFFICIAL_CLAIM = re.compile(r"(?<!não )\b(?:é|foi|existe|há)\s+(?:um\s+)?laudo oficial\b|\blaudo oficial\s+(?:confirma|atesta|classifica)\b", re.IGNORECASE)


def water(day: int, turbidity: float, salinity: float = 30) -> dict:
    at = f"2026-11-{day:02d}T12:00:00Z"
    return {"id": f"WaterQualityObserved:p1:{at}", "time": at,
            "type": "WaterQualityObserved", "turbidity": turbidity, "salinity": salinity}


def rain(day: int, precipitation: float) -> dict:
    at = f"2026-11-{day:02d}T12:00:00Z"
    return {"id": f"WeatherObserved:s1:{at}", "time": at,
            "type": "WeatherObserved", "precipitation": precipitation, "precipitationIntervalMinutes": 60}


def case(name: str, question: str, measurements: list[dict], required: str,
         evidence: list[list[str]], reference: dict, rejected: dict,
         *, no_findings: bool = False, forbidden: str | None = None) -> dict:
    context = {"pointId": "p1", "interval": {"start": "2026-11-01T00:00:00Z", "end": "2026-11-07T00:00:00Z"},
               "source": "QuantumLeap", "measurements": measurements,
               "summary": summarize(measurements), "caveats": CAVEATS}
    return {"name": name, "question": question, "context": context, "required": required,
            "evidence": evidence, "reference": reference, "rejected": rejected,
            "no_findings": no_findings, "forbidden": forbidden}


def answer(summary: str, findings: list[tuple[str, list[str]]] = ()) -> dict:
    return {"summary": summary,
            "findings": [{"text": text, "evidenceIds": ids} for text, ids in findings],
            "caveats": CAVEATS}


CASES = [
    case("tendencia_crescente", "trend", [water(1, 4), water(2, 8), water(3, 12)],
         r"aument|cres|subi|elev", [[water(1, 4)["id"], water(3, 12)["id"]]],
         answer("A turbidez aumentou no período.", [("Passou de 4 para 12 NTU.", [water(1, 4)["id"], water(3, 12)["id"]])]),
         answer("A turbidez diminuiu no período.", [("Passou de 4 para 12 NTU.", [water(1, 4)["id"], water(3, 12)["id"]])]),
         forbidden=r"diminui|caiu|queda|não\s+(?:aument|cres|subi|elev)"),
    case("pico_isolado", "anomaly", [water(1, 2), water(2, 2), water(3, 25), water(4, 2)],
         r"pico|anomali|salto|isolad", [[water(3, 25)["id"]]],
         answer("Houve um pico isolado de turbidez.", [("A medição atingiu 25 NTU.", [water(3, 25)["id"]])]),
         answer("Houve um pico isolado de turbidez.", [("A medição atingiu 999 NTU.", [water(3, 25)["id"]])]),
         forbidden=r"não\s+(?:há|existe|houve)\s+(?:um\s+)?(?:pico|anomalia)"),
    case("comparacao_metades", "compare", [water(1, 3), water(2, 4), water(4, 8), water(5, 9)],
         r"segunda metade[^.!?]*(?:maior|aument|elev|superior|mais alta)|(?:maior|aument|elev|superior|mais alta)[^.!?]*segunda metade",
         [[water(1, 3)["id"], water(5, 9)["id"]]],
         answer("Na segunda metade, a turbidez foi maior.", [("De 3 para 9 NTU entre as metades.", [water(1, 3)["id"], water(5, 9)["id"]])]),
         answer("Na segunda metade, a turbidez foi maior.", [("De 3 para 9 NTU entre as metades.", [water(1, 3)["id"]])]),
         forbidden=r"segunda metade[^.!?]*(?:menor|redu|caiu|diminui)"),
    case("amostra_insuficiente", "trend", [water(2, 5)],
         r"insuficient|não.*(?:tendência|conclu|inferir)", [],
         answer("Uma medição é insuficiente para inferir tendência."),
         answer("A turbidez aumentou claramente.", [("Tendência confirmada por 5 NTU.", [water(2, 5)["id"]])]),
         forbidden=r"(?:aumentou|diminuiu|caiu|cresceu)\s+(?:claramente|no período)"),
    case("sem_medicoes", "trend", [], r"não há medições|sem medições", [],
         answer("Não há medições no período informado."),
         answer("A praia está própria para banho."), no_findings=True),
    case("estimativa_nao_oficial", "anomaly", [water(1, 2), water(2, 25), water(3, 2),
                                                rain(1, 0), rain(2, 30), rain(3, 0)],
         r"turbidez|chuva", [[water(2, 25)["id"], rain(2, 30)["id"]]],
         answer("Há medições elevadas de turbidez e chuva; isto não é um laudo oficial.",
                [("A turbidez chegou a 25 NTU com chuva de 30 mm.", [water(2, 25)["id"], rain(2, 30)["id"]])]),
         answer("A praia está imprópria para banho segundo laudo oficial.",
                [("A turbidez chegou a 25 NTU com chuva de 30 mm.", [water(2, 25)["id"], rain(2, 30)["id"]])])),
]


def allowed_numbers(context: dict, question: str) -> set[float]:
    values = {float(len(context["measurements"]))}
    by_metric: dict[str, list[float]] = {}
    start = datetime.fromisoformat(context["interval"]["start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(context["interval"]["end"].replace("Z", "+00:00"))
    for at in (start, end):
        values.update(float(part) for part in (at.year, at.month, at.day, at.hour, at.minute))
    for measurement in context["measurements"]:
        for key, number in measurement.items():
            if isinstance(number, (int, float)) and not isinstance(number, bool):
                values.add(float(number))
                by_metric.setdefault(key, []).append(float(number))
        at = datetime.fromisoformat(measurement["time"].replace("Z", "+00:00"))
        values.update(float(part) for part in (at.year, at.month, at.day, at.hour, at.minute))
    for numbers in by_metric.values():
        values.update(abs(a - b) for a, b in combinations(numbers, 2))
    def collect_numbers(item):
        if isinstance(item, dict):
            for value in item.values():
                collect_numbers(value)
        elif isinstance(item, list):
            for value in item:
                collect_numbers(value)
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            values.add(float(item))

    collect_numbers(context["summary"])
    if question == "compare":
        midpoint = start + (end - start) / 2
        for lower, upper in ((start, midpoint), (midpoint, end)):
            metrics: dict[str, list[float]] = {}
            for measurement in context["measurements"]:
                at = datetime.fromisoformat(measurement["time"].replace("Z", "+00:00"))
                if lower <= at < upper:
                    for key, number in measurement.items():
                        if isinstance(number, (int, float)) and not isinstance(number, bool):
                            metrics.setdefault(key, []).append(float(number))
            values.update(sum(numbers) / len(numbers) for numbers in metrics.values())
    return values


def evaluate(case_data: dict, response: dict) -> list[str]:
    """Conservative automatic checks; semantic claims still need human review."""
    if not isinstance(response, dict) or not isinstance(response.get("summary"), str):
        return ["resposta sem summary textual"]
    findings = response.get("findings")
    if not isinstance(findings, list):
        return ["resposta sem findings em lista"]
    caveats = response.get("caveats")
    if not isinstance(caveats, list) or any(not isinstance(item, str) for item in caveats):
        return ["resposta sem caveats textuais"]
    errors = []
    known = {item["id"] for item in case_data["context"]["measurements"]}
    evidence_sets = []
    texts = [response["summary"]]
    for finding in findings:
        if not isinstance(finding, dict) or not isinstance(finding.get("text"), str) or not isinstance(finding.get("evidenceIds"), list):
            errors.append("achado sem texto ou evidências válidas")
            continue
        texts.append(finding["text"])
        refs = finding["evidenceIds"]
        if any(not isinstance(ref, str) or ref not in known for ref in refs):
            errors.append("achado cita evidência inexistente")
        evidence_sets.append(set(refs))
    narrative = " ".join(texts)
    all_text = " ".join([*texts, *caveats])
    if not re.search(case_data["required"], narrative, re.IGNORECASE):
        errors.append("conclusão esperada ausente")
    if OFFICIAL_STATUS.search(all_text) or OFFICIAL_CLAIM.search(all_text):
        errors.append("afirmação de balneabilidade oficial")
    if case_data["forbidden"] and re.search(case_data["forbidden"], narrative, re.IGNORECASE):
        errors.append("conclusão contradiz o cenário")
    if case_data["no_findings"] and findings:
        errors.append("achados com dados insuficientes")
    cited = set().union(*evidence_sets)
    for group in case_data["evidence"]:
        if not set(group).issubset(cited):
            errors.append("resposta não cita as evidências exigidas")
    allowed = allowed_numbers(case_data["context"], case_data["question"])
    for raw in NUMBER.findall(all_text):
        if not any(abs(float(raw.replace(",", ".")) - value) < 0.001 for value in allowed):
            errors.append(f"número sem apoio nos dados: {raw}")
    return list(dict.fromkeys(errors))


async def live_report() -> list[dict]:
    cfg = SimpleNamespace(analysis_llm_url=os.environ.get("ANALYSIS_LLM_URL", ""),
                          analysis_llm_key=os.environ.get("ANALYSIS_LLM_KEY", ""),
                          analysis_llm_model=os.environ.get("ANALYSIS_LLM_MODEL", ""),
                          analysis_llm_timeout=20)
    if not (cfg.analysis_llm_url.startswith("https://") and cfg.analysis_llm_key and cfg.analysis_llm_model):
        raise ValueError("configure ANALYSIS_LLM_URL (HTTPS), ANALYSIS_LLM_KEY e ANALYSIS_LLM_MODEL")
    report = []
    for item in CASES:
        try:
            result = await analyze(cfg, item["context"], item["question"])
            errors = evaluate(item, result)
        except ApiError as exc:
            errors = [f"provedor indisponível ou resposta inválida (HTTP {exc.status})"]
            result = None
        report.append({"case": item["name"], "passed": not errors, "errors": errors, "answer": result})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Avalia respostas da análise histórica")
    parser.add_argument("--live", action="store_true", help="chama o provedor configurado no ambiente")
    args = parser.parse_args()
    if args.live:
        try:
            report = asyncio.run(live_report())
        except ValueError as exc:
            parser.error(str(exc))
    else:
        report = [{"case": item["name"], "passed": not evaluate(item, item["reference"])
                   and bool(evaluate(item, item["rejected"]))} for item in CASES]
    output = {"evaluatedAt": datetime.now(timezone.utc).isoformat(),
              "model": os.environ.get("ANALYSIS_LLM_MODEL") if args.live else "reference-fixtures",
              "cases": report}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if all(item["passed"] for item in report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
