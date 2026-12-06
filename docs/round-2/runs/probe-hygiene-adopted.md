# Empty-result probe and loop hygiene: adopted (2026-11-30)

`R2_EMPTY_PROBE` (an empty search also lists the nearest stored values) and `R2_LOOP_HYGIENE` (an exact repeat of
an earlier tool call is not run again) are on by default in code (`features.flag_default_on`); `0` turns either
off. They do not touch the prompt or the tool specs, and with both off the agent equals the previous reference run.

Evidence (public set, 3 runs against 3, same model, base code, paired over the questions):

| | off | on | difference |
|---|---|---|---|
| Accuracy (self-scored) | 91.8 | 92.4 | +0.6, 95% CI -1.4 to +2.7 points |
| Tokens per question | 14,482 | 13,422 | -7.3%, CI -1,917 to -240 tokens |

The probe fired 21 to 25 times per run; the duplicate refusal never fired. The figures were reported by the
evaluation session and are not re-derived here. The regenerated reference run (`submission/round-2/RUN-INFO.md`)
is a single run and is not a second test of this comparison.
