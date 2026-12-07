import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.analysis_llm import analyze
from tests.analysis_evaluation import CASES, evaluate


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["name"])
def test_reference_answers_pass_and_counterexamples_fail(case):
    assert evaluate(case, case["reference"]) == []
    assert evaluate(case, case["rejected"])


def test_evaluator_rejects_unknown_evidence_and_invented_numbers():
    case = CASES[0]
    answer = {**case["reference"], "findings": [
        {"text": "A turbidez aumentou para 999 NTU.", "evidenceIds": ["desconhecido"]}]}
    errors = evaluate(case, answer)
    assert "achado cita evidência inexistente" in errors
    assert "número sem apoio nos dados: 999" in errors


def test_evaluator_rejects_official_status_even_with_valid_evidence():
    case = CASES[-1]
    answer = {**case["reference"], "summary": "A praia está imprópria para banho; a turbidez e a chuva foram altas."}
    assert "afirmação de balneabilidade oficial" in evaluate(case, answer)


def test_evaluator_rejects_false_official_report_claim():
    case = CASES[-1]
    answer = {**case["reference"], "summary": "Laudo oficial confirma a alta turbidez e chuva."}
    assert "afirmação de balneabilidade oficial" in evaluate(case, answer)


def test_evaluator_checks_caveats_for_official_claims():
    case = CASES[-1]
    answer = {**case["reference"], "caveats": ["Laudo oficial confirma que a praia está própria para banho."]}
    assert "afirmação de balneabilidade oficial" in evaluate(case, answer)


def test_evaluator_accepts_interval_end_and_means_of_temporal_halves():
    case = CASES[2]
    answer = {**case["reference"],
              "summary": "Na segunda metade, a turbidez foi maior até o fim do intervalo, dia 7.",
              "findings": [{"text": "Médias de 3,5 e 8,5 nas duas metades.",
                            "evidenceIds": [item["id"] for item in case["context"]["measurements"]]}]}
    assert evaluate(case, answer) == []


def test_evaluator_does_not_confuse_first_half_with_second_half():
    case = CASES[2]
    answer = {**case["reference"], "summary": "Na segunda metade, a turbidez aumentou.",
              "findings": [
                  {"text": "Na primeira metade a turbidez foi menor.",
                   "evidenceIds": [case["evidence"][0][0]]},
                  {"text": "Na segunda metade a turbidez foi maior.",
                   "evidenceIds": [case["evidence"][0][1]]}]}
    assert evaluate(case, answer) == []


def test_evaluator_accepts_factual_findings_with_one_sample():
    case = CASES[3]
    answer = {**case["reference"], "findings": [
        {"text": "A medição de turbidez foi 5.",
         "evidenceIds": [case["context"]["measurements"][0]["id"]]}]}
    assert evaluate(case, answer) == []


def test_evaluator_accepts_evidence_split_across_findings():
    case = CASES[-1]
    answer = {**case["reference"], "findings": [
        {"text": "A turbidez chegou a 25.", "evidenceIds": [case["evidence"][0][0]]},
        {"text": "A chuva chegou a 30.", "evidenceIds": [case["evidence"][0][1]]}]}
    assert evaluate(case, answer) == []


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["name"])
def test_provider_response_is_checked_against_scenario(case):
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions", analysis_llm_key="test-key",
                          analysis_llm_model="test-model", analysis_llm_timeout=2)

    def respond(request):
        sent = json.loads(request.content)
        if case["question"] == "compare":
            assert "primeira metade" in sent["messages"][1]["content"]
        if case["question"] == "anomaly":
            assert "precipitação" in sent["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(case["reference"])}}]})

    result = asyncio.run(analyze(cfg, case["context"], case["question"], httpx.MockTransport(respond)))
    assert evaluate(case, result) == []
