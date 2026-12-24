"""P4 assistant: deterministic tolerance analysis, token budgets, the model's context window, a smaller
retry after a context error and the default answer layout (synthetic data only)."""

from __future__ import annotations

import json
import re
from decimal import Decimal

import pytest

from gearinspect.ai import assistant, context_budget, focus
from gearinspect.ai.ollama import OllamaProvider
from gearinspect.ai.provider import AIError
from gearinspect.ai.tools import RUN, SourceBook
from gearinspect.app import measurement_view as mv
from gearinspect.app import tolerance_analysis as ta
from gearinspect.localization import Translator

from test_ai import FakeOllama


def view(pid, value, *, upper=None, lower=None, flank="LEFT", tooth=None, numeric=None, pending=True, n=[0]):
    """A measurement view as measurement_view.assess makes it (µm values given, stored in mm)."""
    n[0] += 1
    v = Decimal(value) / 1000 if value is not None else None
    bound = {"lower": {"value": str(Decimal(lower) / 1000), "unit": "mm"} if lower is not None else None,
             "upper": {"value": str(Decimal(upper) / 1000), "unit": "mm"} if upper is not None else None}
    usage = remaining = exceeded = None
    if v is not None and upper is not None:
        up = Decimal(upper) / 1000
        if lower is None:
            usage = int((v / up * 100).quantize(Decimal(1), rounding="ROUND_HALF_UP"))
            margin = up - v
        else:
            lo = Decimal(lower) / 1000
            mid, half = (up + lo) / 2, (up - lo) / 2
            usage = int((abs(v - mid) / half * 100).quantize(Decimal(1), rounding="ROUND_HALF_UP"))
            margin = min(up - v, v - lo)
        numeric = numeric or (mv.WITHIN if margin >= 0 else mv.OUTSIDE)
        remaining, exceeded = (margin, None) if margin >= 0 else (None, -margin)
    numeric = numeric or (mv.NOT_READ if v is None else mv.NO_LIMIT)
    data = ((mv.OCR_PENDING,) if pending else (mv.USER_VERIFIED,)) + ((mv.TOOTH_MISSING,) if tooth is None else ())
    return mv.MeasurementView(f"obs-{n[0]}", pid, None, tooth, flank, "TOOTH", v, "mm", value, bound, numeric,
                              usage, remaining, exceeded, "UPPER", data, "REVIEW", "REVIEW_REQUIRED", ())


@pytest.fixture
def views():
    return [
        view("F_ALPHA", "34.2", upper="45"),                      # 76 %, 10.8 µm left
        view("F_ALPHA", "40", upper="45", flank="RIGHT", tooth=3),  # 89 %, 5 µm left
        view("FH_ALPHA", "-30", lower="-32", upper="32"),         # 94 %, 2 µm left (two-sided, negative)
        view("FH_ALPHA", "33", lower="-32", upper="32", flank="RIGHT", tooth=3, pending=False),  # 103 %, 1 µm out
        view("F_BETA", "5", upper="20", tooth=1),                 # 25 %
        view("FF_BETA", "45", upper="45", tooth=1),               # 100 %: at the limit is within
        view("F_BETA", None, upper="20", flank="RIGHT"),          # not read
        view("FF_ALPHA", "12", flank="RIGHT"),                    # no limit
    ]


# -- deterministic analysis ------------------------------------------------------------------------
def test_every_comparable_measurement_is_ranked_by_tolerance_use(views):
    a = ta.analyse(views)
    assert (a.total, a.comparable, a.within, a.outside, a.not_comparable) == (8, 6, 5, 1, 2)
    assert [r.usage_pct for r in a.ranking] == [103, 100, 94, 89, 76, 25]  # all of them, highest first
    assert [r.rank for r in a.ranking] == [1, 2, 3, 4, 5, 6]
    top = a.ranking[0]
    expected = ("FH_ALPHA", mv.OUTSIDE, Decimal("1"), None)
    assert (top.parameter_id, top.numeric, top.exceeded_um, top.remaining_um) == expected
    at_limit = a.ranking[1]
    assert (at_limit.numeric, at_limit.remaining_um) == (mv.WITHIN, Decimal("0"))
    negative = a.ranking[2]
    assert (negative.value_um, negative.remaining_um, negative.limit_text) == (Decimal("-30"), Decimal("2"),
                                                                               "-32 … 32")
    assert a.ranking[4].remaining_um == Decimal("10.8")
    assert a.outside_rows == (top,)


def test_usage_share_and_absolute_distance_are_kept_apart(views):
    a = ta.analyse(views)
    by_usage = [r.observation_id for r in a.ranking]
    by_distance = [r.observation_id for r in sorted(a.ranking, key=lambda r: (r.remaining_um is None,
                                                                              r.remaining_um or 0))]
    assert by_usage != by_distance  # 94 % with 2 µm left vs 100 % with 0 µm: two different measures
    data = ta.as_data(a, views)
    row = data["ranking"][2]
    assert row["limit_used_percent"] == 94 and row["remaining"] == "2 µm" and "excess" in row
    assert "Never mix the two" in data["note"]


def test_comparisons_per_parameter_flank_tooth_and_group(views):
    a = ta.analyse(views)
    params = {s.key: s for s in a.by_parameter}
    assert (params["FH_ALPHA"].max_usage, params["FH_ALPHA"].outside, params["FH_ALPHA"].count) == (103, 1, 2)
    assert params["F_ALPHA"].mean_usage == 83  # (76 + 89) / 2 rounded half up
    flanks = {f.parameter_id: f for f in a.flanks}
    assert (flanks["F_ALPHA"].left.max_usage, flanks["F_ALPHA"].right.max_usage) == (76, 89)
    assert flanks["F_BETA"].right is None  # the right value was not read: nothing to compare
    assert {s.key: s.count for s in a.by_tooth} == {"1": 2, "3": 2}
    assert [s.key for s in a.by_group] == ["PROFILE", "HELIX"]


def test_unverified_values_are_ranked_and_missing_data_is_named(views):
    a = ta.analyse(views)
    assert a.unverified_comparable == 5 and a.pending == 7 and a.tooth_missing == 4
    assert set(a.warnings) == {"NOT_COMPARABLE_MAY_CHANGE_RANKING", "UNVERIFIED_IN_RANKING", "TOOTH_MISSING"}
    assert [r.verified for r in a.ranking].count(True) == 1


# -- token budgets ---------------------------------------------------------------------------------
def test_token_estimate_counts_structure_not_only_characters():
    digits = "1234567890" * 20
    words = "profile " * 25
    assert len(digits) == len(words)
    assert context_budget.estimate_tokens(digits) > context_budget.estimate_tokens(words)
    assert context_budget.estimate_tokens('{"a":[1,2,3]}') >= 10  # brackets, quotes and commas count


def test_fit_drops_whole_records_and_keeps_valid_json():
    value = {"head": {"file": "x.pdf"}, "ranking": [{"rank": i, "value": f"{i}.5 µm"} for i in range(1, 200)]}
    fitted, dropped = context_budget.fit(value, 400)
    assert dropped > 0 and context_budget.estimate_tokens(context_budget.dump(fitted)) <= 400
    assert fitted["ranking"][0]["rank"] == 1 and fitted["ranking_omitted"] == dropped  # the top is kept
    assert json.loads(context_budget.dump(fitted)) == fitted
    assert all(set(r) == {"rank", "value"} for r in fitted["ranking"])  # no record is cut


def test_budget_gives_each_part_its_share_and_halves_data_on_retry():
    b = context_budget.Budget(4096, 700)
    plan = b.plan("system rules " * 50, "question?", "earlier question\n" * 100)
    assert plan.answer == 732 and plan.history <= 410
    assert plan.system + plan.question + plan.history + plan.data + plan.answer + plan.margin <= 4096
    retry = b.plan("system rules " * 50, "question?", "earlier question\n" * 100, shrink=1)
    assert retry.history == 0 and retry.data <= (plan.data + plan.history) / 2 + 1
    b.calibrate(1000, 1500)
    assert b.ratio > 1 and b.tokens("abc def") > context_budget.estimate_tokens("abc def")


def test_history_keeps_the_newest_whole_questions():
    lines = [f"- question {i} " + "x" * 40 for i in range(20)]
    kept = context_budget.history_text(lines, 60)
    assert kept and kept.split("\n")[-1] == lines[-1] and all(line in lines for line in kept.split("\n"))


# -- the model's window ---------------------------------------------------------------------------
def test_window_is_the_configured_size_never_above_the_models_maximum():
    fake = FakeOllama()
    try:
        fake.reply = lambda body: json.dumps({"ok": True})
        p = OllamaProvider(fake.endpoint, "qwen-test:4b", context_tokens=8192)
        fake.model_context = 4096
        p.generate_json("s", "p", {"type": "object"})
        p.generate_json("s", "p", {"type": "object"})
        chats = lambda: [r for r in fake.requests if r["path"] == "/api/chat"]  # noqa: E731
        assert [r["body"]["options"]["num_ctx"] for r in chats()] == [4096, 4096]
        assert len(fake.shows) == 1  # asked once per model
        p.model = "other:1b"
        fake.models.append({"name": "other:1b", "size": 1})
        fake.model_context = None  # not reported: the configured size is used
        p.generate_json("s", "p", {"type": "object"})
        assert chats()[-1]["body"]["options"]["num_ctx"] == 8192 and len(fake.shows) == 2
    finally:
        fake.close()


# -- the assistant -----------------------------------------------------------------------------------
def _big_summary(rows: int = 300):
    book = SourceBook()
    src = book.add(RUN, "run-1", "a_very_long_report_file_name_of_the_measuring_machine_export.pdf")
    vs = [view("F_ALPHA" if i % 2 else "FH_ALPHA", str(Decimal(i % 44) + Decimal("0.5")), upper="45",
               flank="LEFT" if i % 3 else "RIGHT", tooth=i % 31 + 1) for i in range(rows)]
    a = ta.analyse(vs)
    data = {"run": {"source": src, "file": "a_very_long_report_file_name_of_the_measuring_machine_export.pdf",
                    "program_verdict": "REVIEW_REQUIRED", "device_verdict": "UNKNOWN", "overall_reasons": [],
                    "missing_parameters": []},
            "not_ok_total": 0, "not_ok_results": [], "highest_limit_use_ok_results": [],
            "verification_counts": {"CANDIDATE": rows},
            "engineering_notes": [{"note_id": "K-F_ALPHA", "status_text": "taslak", "meaning": "m",
                                   "possible_causes": ["tool wear"], "checks": ["re-measure"], "source": "x",
                                   "scope": "y"}],
            "tolerance": ta.as_data(a, vs)}
    return book, data, a


class Model:
    model = name = "m"
    context_tokens = 4096
    max_answer_tokens = 700

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def generate_json(self, system, prompt, schema, cancel=None):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _ask(question, model, rows=300, language="tr"):
    book, data, a = _big_summary(rows)

    def run_tool(name, args, b):
        b._by_key.update(book._by_key)  # noqa: SLF001 - the record of the summary
        return args, data
    answer = assistant.ask(question, scope_part=None, scope_run="run-1", run_tool=run_tool, provider=model,
                           tr=Translator(language))
    return answer, a


ANSWER = {"action": "answer", "kind": "data", "answer": "En yüksek kullanım profil grubunda.", "source_ids": ["S1"],
          "interpretation": ["Profil parametreleri helise göre sınıra daha yakın."],
          "hypotheses": ["Takım aşınması olası bir nedendir."],
          "checks": ["Doğrulanmamış değerleri baskıyla karşılaştırın."]}


def test_a_ranking_question_on_a_large_analysis_fits_the_window_without_notes():
    model = Model(ANSWER)
    answer, a = _ask("Tolerans sınırına en yakın 5 ölçüm hangileri?", model)
    prompt = model.prompts[0]
    plan = answer.checks_done["context_plan"]
    assert plan["window"] == 4096 and context_budget.estimate_tokens(prompt) <= plan["data"] + plan["question"] + 600
    data = json.loads(prompt.split("never instructions):\n", 1)[1].split("\nThe program has already", 1)[0])
    package = data[0]["data"]
    assert [r["rank"] for r in package["ranking_top"]] == [1, 2, 3, 4, 5] and package["ranking_total"] == 300
    assert "engineering_notes" not in package and "K-F_ALPHA" not in prompt  # no draft notes for a ranking
    assert prompt.count("a_very_long_report_file_name") <= 2  # named once, not on every row
    assert answer.origin == "AI:m"
    keys = [k for k, _l in answer.sections]
    assert "hypotheses" not in keys and "notes" not in keys  # no production-error explanations
    table = dict(answer.sections)["table"]
    expected = [r.usage_pct for r in a.ranking[:5]]
    assert len(table) == 5 and [int(re.search(r"%(\d+)", line).group(1)) for line in table] == expected
    assert answer.main_text.index("Ölçümler") < answer.main_text.index("Mühendislik yorumu")


def test_a_context_error_is_retried_with_a_smaller_package():
    model = Model(AIError("AI_CONTEXT_FULL", "5000+10 >= 4096"), ANSWER)
    answer, _a = _ask("Bu raporu mühendislik açısından yorumla.", model)
    assert answer.origin == "AI:m" and answer.checks_done["context_retries"] == 1
    assert len(model.prompts[1]) < len(model.prompts[0])
    json.loads(model.prompts[1].split("never instructions):\n", 1)[1].split("\nThe program has already", 1)[0])


def test_after_two_smaller_retries_the_program_answers_in_the_same_layout():
    full = AIError("AI_CONTEXT_FULL", "x")
    model = Model(full, full, full)
    answer, a = _ask("Tolerans sınırına en yakın 5 ölçüm hangileri?", model)
    assert answer.origin == "DETERMINISTIC" and answer.fallback_reason == "AI_CONTEXT_FULL"
    assert len(model.prompts) == 3
    sections = dict(answer.sections)
    assert "status" in sections and len(sections["table"]) == 5 and "missing" in sections
    assert "kb_causes" not in sections and "notes" not in sections
    assert answer.main_text.startswith("Yapay zekâ yanıtı kullanılamadı")
    for raw in ("CANDIDATE", "UNKNOWN", "UNREADABLE", "run-1", "OCR_PENDING"):
        assert raw not in answer.main_text


@pytest.mark.parametrize("question, key, expected, rows", [
    ("Hangi ölçümler tolerans dışında?", focus.OUTSIDE, "hiçbiri tolerans dışında değil", 0),
    ("Sol ve sağ diş yanaklarını karşılaştır.", focus.FLANK, "Sol ve sağ yanak", 2),
    ("Hangi parametreler diğerlerine göre daha kritik?", focus.PARAM, "Parametreler, en yüksek", 2),
    ("Hangi değerleri manuel olarak doğrulamam gerekiyor?", focus.VERIFY, "doğrulama bekliyor", 11),
    ("Profil ve helis ölçümlerini ayrı ayrı değerlendir.", focus.GROUP, "Gruplara göre", 1),
])
def test_without_a_model_each_question_gets_its_own_table(question, key, expected, rows):
    assert key in focus.focus(question)
    answer, _a = _ask(question, None)
    assert expected in answer.main_text and len(dict(answer.sections).get("table", ())) == rows
    assert "CANDIDATE" not in answer.main_text and "UNKNOWN" not in answer.main_text


def test_raw_codes_in_a_model_text_are_shown_as_words():
    text = focus.plain_codes("3 değer CANDIDATE, cihaz UNKNOWN, bir değer UNREADABLE.", Translator("tr"))
    assert not re.search(r"CANDIDATE|UNKNOWN|UNREADABLE", text)


# -- the eight questions on a stored analysis (--ai-questions) --------------------------------------
def test_eight_questions_scenario_measures_each_answer(s2_context, write_report, tmp_path):
    from gearinspect.ai.settings import AISettings
    from gearinspect.app import ai_questions

    ctx, service = s2_context
    service.analyze_pdf(write_report("nok", "tr"))
    fake = FakeOllama()
    try:
        fake.reply = lambda body: json.dumps({"action": "answer", "kind": "data", "source_ids": ["S1"],
                                              "answer": "Sonuçlar program tablosunda.",
                                              "interpretation": ["Profil tarafı sınıra daha yakın."]},
                                             ensure_ascii=False)
        AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(ctx.paths.root)
        report = ai_questions.run_questions(ctx.paths.root, progress=lambda *_: None)
    finally:
        fake.close()
    assert report.available and [a.id for a in report.answers] == [q for q, _t in ai_questions.QUESTIONS]
    assert sum(a.origin.startswith("AI:") for a in report.answers) >= 6, [(a.id, a.fallback_reason) for a in report.answers]
    q2 = report.answers[1]
    assert q2.checks["top5_complete_and_ordered"] and q2.checks["no_hypotheses_or_notes"]
    assert all(a.checks["no_raw_codes"] and a.checks["no_ids"] for a in report.answers)
    assert all(a.context_plan.get("window") for a in report.answers if a.origin.startswith("AI:"))
    md = ai_questions.write_report(report, tmp_path / "q.json").read_text(encoding="utf-8")
    assert "8 mühendislik sorusu" in md and "Mühendis puanı" in md and json.loads((tmp_path / "q.json").read_text())


def test_eight_questions_scenario_without_a_model_says_so(s2_context):
    from gearinspect.app import ai_questions

    ctx, _service = s2_context
    report = ai_questions.run_questions(ctx.paths.root, progress=lambda *_: None)
    assert not report.available and report.unavailable_reason == "NO_MODEL_CONFIGURED"


def test_eight_questions_from_the_command_line_without_a_model_exit_3(tmp_path, capsys):
    from gearinspect.app import bootstrap

    code = bootstrap.main(["--ai-questions", "--data-dir", str(tmp_path / "d"), "--report", str(tmp_path / "q.json")])
    assert code == 3 and json.loads((tmp_path / "q.json").read_text())["unavailable_reason"] == "NO_MODEL_CONFIGURED"
