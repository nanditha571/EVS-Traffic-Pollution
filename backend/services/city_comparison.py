from collections import defaultdict
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
from statistics import fmean
from time import time
from urllib.request import urlopen

from scipy.stats import pearsonr, spearmanr
from .provider_http import ProviderAPIError
from .station_history import archive, accept, normalize_parameter


@lru_cache(maxsize=1)
def congestion():
    with urlopen("https://raw.githubusercontent.com/ActiveConclusion/COVID19_mobility/8c043881e302463d5c6bb15a56cbf663136b2b97/tomtom_reports/tomtom_trafic_index.csv", timeout=40) as r:
        data = r.read(24000000)
    if sha256(data).hexdigest() != "be697f865b07bac0a0935dcf6ab0ce4d7104e1eabe2f589d4d9e1f71bf6596a4":
        raise ProviderAPIError("Traffic archive failed integrity check")
    return {line.split(",")[2]:int(line.split(",")[3]) for line in data.decode().splitlines()
            if line.startswith("India,Bengaluru,")}


def pair(days, traffic, sites, names, pollutant):
    available = days & traffic.keys()
    panel = sorted(s for s in sites if available and
                   sum((d,pollutant) in sites[s]["readings"] for d in available) >= .75*len(available))
    rows = []
    for d in sorted(days):
        values = [sites[s]["readings"].get((d,pollutant)) for s in panel]
        pm = fmean(v[0] for v in values) if len(panel)>=3 and all(values) else None
        rows.append(dict(date=d, congestion=traffic.get(d), pm=pm))
    pairs = [r for r in rows if r["pm"] is not None and r["congestion"] is not None]
    x, y = [r["congestion"] for r in pairs], [r["pm"] for r in pairs]
    valid = len(x)>=7 and len(set(x))>1 and len(set(y))>1
    return dict(rows=rows, matched=len(x), traffic_days=len(available), stations=[names[s] for s in panel],
                mean_congestion=fmean(x) if x else None, mean_pm=fmean(y) if y else None,
                pearson=float(pearsonr(x,y)[0]) if valid else None,
                spearman=float(spearmanr(x,y)[0]) if valid else None)


def compare(key,start,end,pm):
    traffic = congestion()
    epoch = int(time()//3600)
    names = {r["station_id"]:r["station_name"] for r in archive(key,"stations",None,None,epoch)}
    days = {str(start+timedelta(days=i)) for i in range((end-start).days+1)}
    sites = defaultdict(lambda: {"readings":{}})
    for offset in range(0,len(days),120):
        first = start+timedelta(days=offset)
        for r in archive(key,"measurements",first,min(end,first+timedelta(days=119)),epoch):
            if (r["station_id"] in names and r.get("min") is not None and r["min"]>=0
                    and normalize_parameter(r["parameter_name"])==pm):
                accept(sites[r["station_id"]],days,r["period_start"][:10],pm,r["mean"],r["n"],r["unit"],"XKDR")
    return pair(days,traffic,sites,names,pm)
