from scipy import stats

def interpret(r):
    if r is None:
        return "No meaningful correlation"
    a = abs(r)
    sign = "positive" if r >= 0 else "negative"
    if a < 0.3:
        label = "weak" if r else "no"
    elif a < 0.5:
        label = "moderate"
    elif a < 0.7:
        label = "strong"
    else:
        label = "very strong"
    if a < 0.1:
        return "No meaningful correlation"
    return f"{label.capitalize()} {sign}"

def calculate(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pairs) < 3:
        return {"pearson": None, "pearson_p": None, "spearman": None, "spearman_p": None,
                "observations": len(pairs), "interpretation": "Insufficient observations"}
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    if len(set(xs)) == 1 or len(set(ys)) == 1:
        return {"pearson": None, "pearson_p": None, "spearman": None, "spearman_p": None,
                "observations": len(pairs), "interpretation": "Constant values"}
    pr = stats.pearsonr(xs, ys)
    sr = stats.spearmanr(xs, ys)
    return {"pearson": round(float(pr.statistic), 4), "pearson_p": round(float(pr.pvalue), 6),
            "spearman": round(float(sr.statistic), 4), "spearman_p": round(float(sr.pvalue), 6),
            "observations": len(pairs), "interpretation": interpret(float(pr.statistic))}
