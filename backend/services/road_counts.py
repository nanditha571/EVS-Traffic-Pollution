"""Two-way 24-hour counts from the Bengaluru North–South tunnel DPR, tables 52 & 54.

Dates are month-precision only. Never insert these into dated traffic_data.
Locality tags identify named route endpoints, not the position of a counter.
"""
from datetime import date
from statistics import mean

SOURCE = ("https://data.opencity.in/dataset/c56973c8-fe30-45e8-a0cf-b97d954f6db4/"
          "resource/0f8973ae-bd3a-4d73-967e-bb8c3d7c7c0d/download/volume-i-main-report-2.pdf#page=143")
BEGIN, END = date(2024, 8, 1), date(2024, 8, 31)
# Road, first direction, count in that direction, reverse count, route endpoints in the app.
SITES = (
    ("NH 44 · Bellary Road, Sahakar Nagar", "Yelahanka → Hebbal", 144592, 143651, ("Hebbal",)),
    ("ORR · Nagavara Park", "Bellary Road → Nagavara", 117553, 104770, ()),
    ("ORR · Devinagar, BEL Circle", "Hebbal → Yeshwanthpur", 74262, 65531, ("Hebbal", "Yeshwanthpur")),
    ("AH 47 · Science Gallery", "Mekhri Circle → Airport", 128808, 117269, ()),
    ("Guttahalli Main Road · Uniworth Plaza", "Mahalakshmi Gudi Circle → Golf Club", 103247, 100557, ()),
    ("NR Road · Silver Jubilee Park", "Kempegowda Tower → Chamrajpet", 82397, 98192, ()),
    ("Siddapura Road · Agrasena Bhavana", "Ashoka Pillar → Mallinge Hospital", 31705, 33370, ()),
    ("Marigowda Road · NIMHANS", "Dairy Circle → Wilson Garden", 54855, 53566, ()),
    ("NH 44 · Madiwala footbridge", "Adugodi → Electronic City", 117725, 114769, ("Electronic City",)),
)


def survey(location, start, end):
    routes = [
        dict(id=i, road=road, direction=direction, forward=forward, reverse=reverse,
             total=forward + reverse)
        for i, (road, direction, forward, reverse, endpoints) in enumerate(SITES, 1)
        if not location or location in endpoints
    ]
    includes_month = (not start or start <= BEGIN) and (not end or end >= END)
    rows = routes if includes_month else []
    return dict(source=SOURCE, survey_month="2024-08", date_precision="month",
                unit="vehicles per site per 24 hours", includes_month=includes_month,
                route_count=len(routes), rows=rows,
                mean=round(mean(row["total"] for row in rows), 2) if rows else None)
