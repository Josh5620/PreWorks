# E2 behaviour patterns: results

Runs: run-e429d58f73c9, run-ce38f0b5959b, run-6f1aab20ae3a, run-102ab579dbf4, run-e055dd1e8209. Commit: `26ce19b49610b7bf5273cb0f9704048a61cc4ccb`.

| Pattern | Kind | Outcome | Finding |
|---|---|---|---|
| P1 | model test | reproduced | street 0.588, nearby 0.464, area 0.441; street - area +0.147 (+0.105 to +0.190) |
| P2 | persona fidelity | contradicted | -0.082 (-0.140 to -0.023) |
| P3 | persona fidelity | reproduced | all +0.382 (+0.347 to +0.416); severity 0.7 or less +0.422 (+0.376 to +0.468) |
| P4 | persona fidelity | reproduced | +0.454 (+0.371 to +0.536) |
| P5 | model test | reproduced | +0.210 (+0.115 to +0.307) |
| P6 | model test | reproduced | mean s +0.015 against a null 95th percentile +0.013; sign agreement 65% against 60% by chance |
| P7 | model test | reproduced | on > off: +0.061 (+0.045 to +0.077), 219 matched |

## Full numbers

```json
{
  "commit": "26ce19b49610b7bf5273cb0f9704048a61cc4ccb",
  "exploratory": false,
  "problems": [],
  "runs": [
    "run-e429d58f73c9",
    "run-ce38f0b5959b",
    "run-6f1aab20ae3a",
    "run-102ab579dbf4",
    "run-e055dd1e8209"
  ],
  "memory_off": [
    "run-7ab34c984f47",
    "run-78f83e0ee719",
    "run-51fa988d40ff"
  ],
  "patterns": [
    {
      "id": "P1",
      "kind": "model",
      "outcome": "reproduced",
      "means": {
        "street": 0.5880165289256198,
        "nearby": 0.46419213973799134,
        "area": 0.4405963302752293
      },
      "counts": {
        "street": {
          "decisions": 121,
          "agents": 91,
          "per_seed": {
            "1": 28,
            "2": 14,
            "3": 24,
            "4": 29,
            "5": 26
          }
        },
        "nearby": {
          "decisions": 229,
          "agents": 171,
          "per_seed": {
            "1": 47,
            "2": 47,
            "3": 49,
            "4": 44,
            "5": 42
          }
        },
        "area": {
          "decisions": 218,
          "agents": 152,
          "per_seed": {
            "1": 40,
            "2": 52,
            "3": 39,
            "4": 42,
            "5": 45
          }
        }
      },
      "ratios": {
        "nearby_street": 0.7894202235881511,
        "area_street": 0.7492924239396029
      },
      "survey_ratios": {
        "nearby_street": 0.83,
        "area_street": 0.64
      },
      "no_stimulus_row": 0,
      "difference": 0.1474201986503904,
      "low": 0.1050070164496767,
      "high": 0.18971666666666703,
      "empty_resamples": 0
    },
    {
      "id": "P2",
      "kind": "persona",
      "outcome": "contradicted",
      "means": {
        "tru_low": 0.4666666666666666,
        "tru_high": 0.5490445859872614
      },
      "counts": {
        "tru_low": {
          "decisions": 192,
          "agents": 69,
          "per_seed": {
            "1": 40,
            "2": 36,
            "3": 35,
            "4": 39,
            "5": 42
          }
        },
        "tru_high": {
          "decisions": 157,
          "agents": 55,
          "per_seed": {
            "1": 34,
            "2": 31,
            "3": 33,
            "4": 29,
            "5": 30
          }
        }
      },
      "difference": -0.08237791932059446,
      "low": -0.13969647475159935,
      "high": -0.022881355932203307,
      "empty_resamples": 0
    },
    {
      "id": "P3",
      "kind": "persona",
      "outcome": "reproduced",
      "all_decisions": {
        "means": {
          "reactive": 0.6966386554621851,
          "calm": 0.31507352941176464
        },
        "counts": {
          "reactive": {
            "decisions": 119,
            "agents": 41,
            "per_seed": {
              "1": 26,
              "2": 21,
              "3": 26,
              "4": 24,
              "5": 22
            }
          },
          "calm": {
            "decisions": 136,
            "agents": 49,
            "per_seed": {
              "1": 32,
              "2": 24,
              "3": 23,
              "4": 33,
              "5": 24
            }
          }
        },
        "difference": 0.3815651260504204,
        "low": 0.3465656229180548,
        "high": 0.4160478598741828,
        "empty_resamples": 0
      },
      "severity_0_7_or_less": {
        "means": {
          "reactive": 0.8135135135135135,
          "calm": 0.3916666666666667
        },
        "counts": {
          "reactive": {
            "decisions": 37,
            "agents": 37,
            "per_seed": {
              "1": 8,
              "2": 7,
              "3": 8,
              "4": 8,
              "5": 6
            }
          },
          "calm": {
            "decisions": 42,
            "agents": 42,
            "per_seed": {
              "1": 10,
              "2": 7,
              "3": 7,
              "4": 11,
              "5": 7
            }
          }
        },
        "difference": 0.4218468468468468,
        "low": 0.3762845849802372,
        "high": 0.4677325581395349,
        "empty_resamples": 0
      }
    },
    {
      "id": "P4",
      "kind": "persona",
      "outcome": "reproduced",
      "means": {
        "eng_high": 0.8386855862584018,
        "eng_low": 0.38505494505494503
      },
      "counts": {
        "eng_high": {
          "decisions": 1339,
          "agents": 47,
          "per_seed": {
            "1": 275,
            "2": 211,
            "3": 252,
            "4": 222,
            "5": 379
          }
        },
        "eng_low": {
          "decisions": 2275,
          "agents": 107,
          "per_seed": {
            "1": 378,
            "2": 398,
            "3": 496,
            "4": 539,
            "5": 464
          }
        }
      },
      "difference": 0.4536306412034568,
      "low": 0.37109513231572594,
      "high": 0.5355460604835471,
      "empty_resamples": 0
    },
    {
      "id": "P5",
      "kind": "model",
      "outcome": "reproduced",
      "means": {
        "street": 0.38016528925619836,
        "area": 0.16972477064220184
      },
      "counts": {
        "street": {
          "decisions": 121,
          "agents": 91,
          "per_seed": {
            "1": 28,
            "2": 14,
            "3": 24,
            "4": 29,
            "5": 26
          }
        },
        "area": {
          "decisions": 218,
          "agents": 152,
          "per_seed": {
            "1": 40,
            "2": 52,
            "3": 39,
            "4": 42,
            "5": 45
          }
        }
      },
      "difference": 0.2104405186139965,
      "low": 0.11490449691682958,
      "high": 0.3072215422276622,
      "empty_resamples": 0
    },
    {
      "id": "P6",
      "kind": "model",
      "counts": {
        "decisions": 1967,
        "per_seed": {
          "1": 342,
          "2": 338,
          "3": 425,
          "4": 407,
          "5": 455
        },
        "left_out": 10
      },
      "outcome": "reproduced",
      "mean_s": 0.015378749364514508,
      "null_p5": 0.008185053380782924,
      "null_p95": 0.012836807320793097,
      "p_one_sided": 0.00029997000299970003,
      "sign_agreement": 0.646539027982327,
      "null_sign_agreement": 0.5993612257310824
    },
    {
      "id": "P7",
      "kind": "model",
      "outcome": "reproduced",
      "direction": "on > off",
      "matched": 219,
      "mean": 0.06073059360730595,
      "low": 0.04497716894977169,
      "high": 0.07651162790697677,
      "level": 0.95
    }
  ]
}
```
