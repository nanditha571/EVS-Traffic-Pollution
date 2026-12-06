import pytest
from backend.services.city_comparison import pair


def study(constant=False, missing=False):
    days = {str(i) for i in range(10)}
    traffic = {str(i): 0 if constant else i for i in range(9)}
    sites = {s: {"readings": {(d, "pm25"): (int(d), "XKDR") for d in days}}
             for s in "abc"}
    if missing:
        del sites["a"]["readings"]["1", "pm25"]
    sites["d"] = {"readings": {("0", "pm25"): (999, "XKDR")}}
    return pair(days, traffic, sites, {s:s for s in sites}, "pm25")


def test_fixed_panel_zero_and_excluded_days():
    result = study(missing=True)
    assert result["stations"] == list("abc")
    assert result["traffic_days"] == 9 and result["matched"] == 8
    assert result["rows"][0]["pm"] == 0
    assert result["rows"][1]["pm"] is None
    assert result["mean_pm"] == result["mean_congestion"] == 35/8
    assert result["pearson"] == pytest.approx(1)
    assert result["spearman"] == pytest.approx(1)


def test_no_spurious_correlations():
    assert study(constant=True)["pearson"] is None
    assert pair({"day"}, {"day": 22}, {}, {}, "pm10")["matched"] == 0
