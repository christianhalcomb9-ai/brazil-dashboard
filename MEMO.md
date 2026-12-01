# Memo: Brazil country dashboard (DRAFT, 500-word limit)

> Before submitting: run the refresh and check every figure below against the dashboard. Fill the **[brackets]** from the live charts. The figures already filled in were read from the sources on 30 Nov 2026.

**Question.** Can Brazil's commodity export earnings keep the real and its government borrowing costs stable as public debt rises and El Niño hits the farm belt?

**Answer (short).** Only partly. Commodity prices are giving Brazil a dollar cushion, but it is narrow and climate-exposed, and the fiscal trend works against it.

**Exports.** The central bank's dollar commodity index (IC-Br) stood at 205.5 in October 2026 (Dec 2005 = 100). Brent averaged $102 per barrel in September 2026, up from about $62 in December 2025. Brazil is a net crude exporter. Coffee averaged 330 ¢/lb in September 2026, which is historically high. Beef has eased from its April 2026 peak (351 ¢/lb) to 301 ¢/lb. Higher dollar prices should support the real. The real exchange rate shows [RER level and direction vs. its mean], and PTAX was R$5.54 per dollar on 27 Nov 2026.

**Government.** Gross general government debt reached 83.7% of GDP in October 2026 and is still rising. The 10-year nominal yield is [X.X% on date], meaning [interpretation: e.g. markets still demand a large premium despite 4.6% inflation]. Growth (2.0% y/y in Q2 2026) and unemployment (5.1%, Aug–Oct 2026) are steady. So the debt reflects fiscal deficits, not recession, and a commodity boom does not close them. IPCA inflation is 4.63% (12 months to October 2026), above the 3% target.

**Climate.** The Oceanic Niño Index reached +2.46 °C (Aug–Oct 2026), a strong El Niño. El Niño typically brings drought to Brazil's north and northeast and excess rain to the south. The farm-belt rainfall chart shows [rainfall anomaly], and the temperature anomaly is [°C]. If coffee and soybean harvests fall, high prices bring in less export revenue, because Brazil has less to sell. That weakens the same cushion that supports the real.

**Bottom line.** [Write 2–3 sentences once the yield and RER are filled in. For example: commodity prices are supporting the currency, but the bond market prices fiscal risk regardless. That sets up the classic emerging-market mismatch: export earnings are cyclical, while the debt keeps growing.]

**Limitations.** Coffee and beef are IMF benchmark prices, not Brazilian export unit values. The real exchange rate is bilateral against the dollar, not trade-weighted. The 10-year yield comes from the Tesouro Direto bond nearest to 10 years, not a constant-maturity curve. Climate data come from three ERA5 sites rather than national crop-weighted averages. The charts show comovement, not causation, at different frequencies and lags.

**How I used AI.** I used Claude to turn my chosen indicators into a working pipeline. It found and checked the official series codes (BCB SGS, IBGE SIDRA, FRED, Tesouro Nacional, NOAA) and wrote the Python refresh script, the GitHub Actions schedule and the HTML dashboard. It also built the one-observation-per-series verification and an offline test. I chose the question and the indicators, reviewed the code, ran the refresh, and checked the reported values against the sources. I also wrote the interpretation. AI did not decide what the data mean.
