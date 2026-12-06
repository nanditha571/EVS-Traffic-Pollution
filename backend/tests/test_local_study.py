from backend.services.local_study import pair, traffic
import pytest


def test_full_dated_file_once_and_daily_weighting():
    study = traffic("Hebbal", "2023-10-25", "2023-12-25", "")
    assert study["records"] == 66
    assert len(study["rows"]) == 52
    assert sum(r["volume"] for r in study["rows"])/52 == pytest.approx(25684.53846)
    assert traffic("Hebbal", "2023-10-25", "2023-12-25", "Hebbal Flyover")["records"] == 30
    assert not traffic("Hebbal", "2026-01-01", "2026-01-02", "")["rows"]


def test_same_date_only_missing_and_constant():
    rows = [dict(date=str(i),volume=i) for i in range(10)]
    daily = [dict(date=str(i),pm25=i,pm25_source="XKDR") for i in range(8)]
    result = pair(rows,daily,"volume","pm25")
    assert result["matched"] == 8 and result["pearson"] == pytest.approx(1)
    assert rows[0]["pm"] == 0 and rows[7]["high"] and "pm" not in rows[8]
    assert "pearson" not in pair([dict(r,volume=1) for r in rows],daily,"volume","pm25")
