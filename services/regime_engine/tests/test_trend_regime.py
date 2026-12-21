from services.regime_engine.trend_regime import classify


def test_bull_and_bear_definitions():
    up = [100 * 1.002 ** i for i in range(260)]
    r = classify("US", up, vix=14.0, adr=1.5)
    assert r.regime.value == "BULL" and r.probability > 0.6 and r.confidence == 1.0
    down = [100 * 0.997 ** i for i in range(260)]          # ~ -54%: below 200DMA, deep drawdown
    r = classify("IN", down, vix=16.0, adr=0.5, inst_net_cr=-2000)
    assert r.regime.value == "BEAR"
    assert any("52-week high" in x for x in r.risks)


def test_high_volatility_overrides():
    up = [100 * 1.002 ** i for i in range(260)]
    assert classify("US", up, vix=35.0, adr=1.0).regime.value == "HIGH_VOLATILITY"
