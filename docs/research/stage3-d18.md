# D18 and memory-off results

```json
{
  "commit": "9d6174df539c4201a99189e05c096182654aa85a",
  "d18": {
    "action_tvd": 0.09822698587598919,
    "full": [
      "run-e4b2fdaf1d7b",
      "run-7160556c8b28",
      "run-423a00439f42"
    ],
    "index": {
      "high": -0.2862486921897213,
      "level": 0.9,
      "low": -0.6977206755043542,
      "matched": 120,
      "mean": -0.4913972358831678,
      "ticks": [
        8,
        119
      ]
    },
    "margin_index": 1.0,
    "margin_upset": 0.05,
    "matched_upset": {
      "high": 0.004747774480712167,
      "level": 0.9,
      "low": -0.013461538461538459,
      "matched": 336,
      "mean": -0.00431547619047619
    },
    "outcome": "pass",
    "verdicts": {
      "index": "equivalent",
      "upset": "equivalent"
    }
  },
  "gated": [
    "u8-seed1",
    "u8-seed2",
    "u8-seed3"
  ],
  "memory_off": {
    "action_tvd": 0.050016594144110915,
    "index_on_minus_off": {
      "high": 1.0752039884537805,
      "level": 0.95,
      "low": 0.5068712999575267,
      "matched": 120,
      "mean": 0.7849556880190532,
      "ticks": [
        8,
        119
      ]
    },
    "p7_memory_on_minus_off": {
      "direction": "on > off",
      "high": 0.09042056074766354,
      "level": 0.95,
      "low": 0.05671296296296296,
      "matched": 216,
      "mean": 0.07361111111111109,
      "outcome": "reproduced"
    },
    "runs": [
      "run-0046e38fe337",
      "run-bb4cf3fe089d",
      "run-f48f941701c1"
    ]
  }
}
```
