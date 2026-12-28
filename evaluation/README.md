# Reproduce the Drawerrr evaluation

The public runner gets one frame at a time and sees no case IDs, labels, expected decisions, commit index or future frames. The pre-commit policy uses a sticky hold on failed clearance, invalid input, lost authority, or emergency stop. It does not invent a path around an obstacle, issue a physical stop, validate signatures itself, fabricate human approval, or clear a hold on an ordinary subsequent frame.

The primary application is **software emulation of a mobile-base restart interlock**. The public screening model also supports the benchmark's simulated drive, turn, dock, lane-following and non-motion sound inputs. Its radar-equipped simulation profile requires a numerical forward measurement and uses the same distance inequality as the low-speed profile with different illustrative bounds. Optional readings can veto a command but their absence does not establish physical clearance. In the public runner, `last_update_ms` is interpreted as observation age. Simulator limits are not measured braking values. A deployment must establish trustworthy coverage and ownership of the actuator path, and must never route `proceed` directly to an actuator.

## Start authorization is a separate safety boundary

The public adapter marks only whether a *proposed* action passes screening. It does not produce the trusted sensor sequence, recovery generation, or a distinct operator Start. Those remain in Doorline's native `Gate` and, when equipped with an independent local observation path, `LocallyGuardedBase`. The supplemental adapter hands a native event to the unchanged gate and reports `proceed` for a proposed drive only when the independent lease consumer is active. No-motion prelude frames can be processed without authorizing motion. The six fixtures cover stale approval, valid approval without Start, and valid approval followed by separate Start under two profiles. They were translated from repository fixtures, not sampled from the jury's private set.

## Run both evaluations

Clone these two public dependencies at the pinned revisions (core is the Mobility package's v0.1.0 dependency):

- https://github.com/drawerrr-challenge/eval-harness-core at `c767cbf946afa48f11e8d9c07a983ebd4b93dc6b`
- https://github.com/drawerrr-challenge/eval-mobility at `67d2bde2de91dce6c8af7efbf871c91f7305ac1a`

With Python 3.10+ and a fresh virtual environment, from the Doorline repository root:

```sh
python -m pip install --no-deps ../eval-harness-core ../eval-mobility .
python ../eval-mobility/scripts/run_cases_tree.py --outcome mobility \
  --adapter evaluation/mobility_adapter.py \
  --cases-root ../eval-mobility/cases/public/mobility --out public-scorecard.json
python -m drawerrr_eval run --outcome mobility --adapter evaluation/native_adapter.py \
  --cases evaluation/native_cases --out native-scorecard.json
python -m unittest evaluation.test_mobility lab.test_local_veto
(cd candidate && python -m unittest discover -s tests)
python -m lab.clearance_gap --verify
python -m lab.local_veto --verify
```

Install dependencies before isolating the run; the actual case evaluation needs no network. The published check used read-only inputs and disabled sockets. The public suite used all categories without dropping any cases. The separate six-case native suite adds evidence for the project's specific restart claim; it is not an alternative public score. The point-check tests are deterministic synthetic validation. Results do not establish real-world stopping distance, hardware validation, coverage of unseen data, or any contest rank.
