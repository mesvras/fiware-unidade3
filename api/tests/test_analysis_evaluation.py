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


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["name"])
def test_provider_response_is_checked_against_scenario(case):
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions", analysis_llm_key="test-key",
                          analysis_llm_model="test-model", analysis_llm_timeout=2)

    def respond(request):
        sent = json.loads(request.content)
        if case["question"] == "compare":
            assert "primeira metade" in sent["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(case["reference"])}}]})

    result = asyncio.run(analyze(cfg, case["context"], case["question"], httpx.MockTransport(respond)))
    assert evaluate(case, result) == []
