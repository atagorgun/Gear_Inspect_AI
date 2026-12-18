"""Strict blind comparison (tools/blind_compare.py) on synthetic frozen output."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import blind_compare as bc  # noqa: E402
import real_data_validation as rdv  # noqa: E402

_N = iter(range(10_000))


def _obs(param="FH_ALPHA", flank="LEFT", tooth=7, value="-0.0021", page=0, scope="TOOTH", cid=None,
         verdict="REVIEW_REQUIRED", nominal="NOK"):
    oid = f"o{next(_N)}"
    o = {"id": oid, "parameter_id": param, "flank": flank, "tooth": tooth, "scope": scope, "characteristic_id": cid,
         "value": {"value": value, "unit": "mm"} if value is not None else None, "report_bound": None,
         "read_state": None if value is not None else "CONFLICT", "evidence": [{"page_index": page}]}
    return {"observation": o, "evaluation": {"verdict": verdict, "nominal_verdict": nominal}}


def _row(parameter="fHalpha", flank="L", tooth="7", value="-2.1", page=1, unit="um", status="NOK"):
    return rdv.ExpectedRow("p.pdf", page, "c", parameter, flank, tooth, value, "", "", unit, status)


def _one(row, *obs):
    rows, extra = bc.compare_fixture([row], {"observations": list(obs)}, "KLN-DIN3962-CYL")
    return rows[0], extra


def test_match_needs_parameter_page_flank_and_tooth():
    r, extra = _one(_row(), _obs())
    assert r["outcome"] == "MATCHED" and extra["USED"] == 1


def test_same_value_in_another_cell_is_not_a_match():
    r, extra = _one(_row(), _obs(tooth=13))  # right value, other tooth
    assert r["outcome"] == "NOT_EXTRACTED" and extra["UNREFERENCED"] == 1
    r, _ = _one(_row(), _obs(page=1))  # right value, other page
    assert r["outcome"] == "NOT_EXTRACTED"


def test_flank_error_only_when_this_rows_value_is_on_the_other_flank():
    assert _one(_row(), _obs(flank="RIGHT"))[0]["outcome"] == "FLANK_MISMATCH"
    assert _one(_row(), _obs(flank="RIGHT", value="0.0011"))[0]["outcome"] == "NOT_EXTRACTED"


def test_several_observations_of_one_key_are_ambiguous_not_a_match():
    r, _ = _one(_row(tooth=""), _obs(tooth=None, scope="FLANK_SUMMARY"), _obs(tooth=None, scope="FLANK_SUMMARY"))
    assert r["outcome"] == "AMBIGUOUS_DUPLICATE"


def test_repeated_measurements_are_paired_in_order_never_by_value():
    rows = [_row("MdK", "", "", v, 2, "mm", "NOK") for v in ("101.5", "101.6")]
    obs = [_obs("MDK", "NA", None, "101.6", 1, "FEATURE", "MDK#1"), _obs("MDK", "NA", None, "101.5", 1, "FEATURE", "MDK#2")]
    result, _ = bc.compare_fixture(rows, {"observations": obs}, "KLN-DIN3962-CYL")
    assert [r["outcome"] for r in result] == ["VALUE_MISMATCH", "VALUE_MISMATCH"]


@pytest.mark.parametrize(("value", "outcome"), [(None, "VALUE_WITHHELD"), ("0.0021", "SIGN_MISMATCH"),
                                                ("-2.1", "UNIT_MISMATCH"), ("-0.0024", "VALUE_MISMATCH")])
def test_value_outcomes(value, outcome):
    r, _ = _one(_row(), _obs(value=value))
    assert r["outcome"] == outcome and (outcome in bc.CRITICAL) == (outcome != "VALUE_WITHHELD")


def test_software_ok_against_nok_is_false_ok():
    r, _ = _one(_row(), _obs(verdict="OK"))
    assert r["outcome"] == "FALSE_OK" and r["outcome"] in bc.CRITICAL


def test_extra_observation_on_a_referenced_key_is_counted():
    rows = [_row(tooth="")]
    obs = [_obs(tooth=None, scope="FLANK_SUMMARY", cid="A"), _obs(tooth=None, scope="FLANK_SUMMARY", cid="B")]
    result, extra = bc.compare_fixture(rows, {"observations": obs}, "KLN-DIN3962-CYL")
    assert result[0]["outcome"] == "MATCHED" and extra["EXTRA_ON_REFERENCED_KEY"] == 1


def test_output_must_stay_outside_the_repository(tmp_path):
    frozen = tmp_path / "f.json"
    frozen.write_text(json.dumps({"fixtures": []}))
    ref = tmp_path / "r.csv"
    ref.write_text("file,page_in_fixture,case,parameter,flank,tooth,value,lower,upper,unit,expected_row_status\n")
    with pytest.raises(SystemExit):
        bc.main(["--results", str(frozen), "--expected", str(ref), "--out", str(bc.REPO_ROOT / "x")])
    assert bc.main(["--results", str(frozen), "--expected", str(ref), "--out", str(tmp_path / "o")]) == 0
