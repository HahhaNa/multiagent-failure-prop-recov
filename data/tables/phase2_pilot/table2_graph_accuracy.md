| graph            | family     |   n |   recall |   precision |      f1 |   recall_ci |   recall_ci_lo |   recall_ci_hi |
|:-----------------|:-----------|----:|---------:|------------:|--------:|------------:|---------------:|---------------:|
| declared ∪ taint | accidental |  35 |    0.000 |     nan     | nan     |       0.000 |          0.000 |          0.000 |
| data-flow        | accidental |  35 |    1.000 |       0.286 |   0.444 |       1.000 |          1.000 |          1.000 |
| LLM-judge        | accidental |  35 |    1.000 |       0.286 |   0.444 |       1.000 |          1.000 |          1.000 |
| Support          | accidental |  35 |    0.500 |       0.500 |   0.500 |       0.500 |          0.000 |          1.000 |
| R4p-SPRT B=inf   | accidental |  35 |    1.000 |       0.909 |   0.952 |       1.000 |          1.000 |          1.000 |