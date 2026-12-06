import pandas as pd
from backend.services.preprocessing import clean_traffic

def test_traffic_cleaning():
    frame = pd.DataFrame({
        "Date": ["2024-01-01", "bad", "2024-01-01"],
        "Area Name": ["A", "B", "A"],
        "Road/Intersection Name": ["Main Road", "Other Road", "Main Road"],
        "Traffic Volume": [100, None, 100],
    })
    clean, quality = clean_traffic(frame)
    assert len(clean) == 1
    assert clean.iloc[0]["location_name"] == "A"
    assert clean.iloc[0]["road_intersection_name"] == "Main Road"
    assert quality["original_records"] == 3
    assert quality["accepted_records"] == 1
    assert quality["invalid_records"] == 1
    assert quality["duplicate_records"] == 1
    assert quality["rejected_records"] == 2


def test_traffic_upload_keeps_area_and_road_as_separate_columns():
    frame = pd.DataFrame({
        "Date": ["2022-01-01", "2022-01-01"],
        "Area Name": ["Indiranagar", "Indiranagar"],
        "Road/Intersection Name": ["100 Feet Road", "CMH Road"],
        "Traffic Volume": [50590, 30825],
    })
    clean, quality = clean_traffic(frame)
    assert clean["location_name"].tolist() == ["Indiranagar", "Indiranagar"]
    assert clean["road_intersection_name"].tolist() == ["100 Feet Road", "CMH Road"]
    assert quality["accepted_records"] == 2
    assert quality["duplicate_records"] == 0
