from backend.services.correlation import calculate

def test_perfect_positive():
    result = calculate([1,2,3,4], [10,20,30,40])
    assert result["pearson"] == 1.0
    assert result["spearman"] == 1.0

def test_insufficient():
    result = calculate([1], [2])
    assert result["observations"] == 1
    assert result["pearson"] is None
