# Doorline

The doorway clears. An operator approves a restart. Before the approval arrives, the doorway is blocked again. When it clears a second time, does the first approval still count?

In the earlier gate it did: both clearances belonged to the same incident. Doorline gives each recovery its own identifier. A second obstruction invalidates the first recovery, so its approval cannot arm the gate. An approval for the new recovery can arm it, but starting still takes a separate request.

[Read the paper](docs/doorline.pdf) · [Original matched results](results.csv) · [Sensor-gap results](lab/clearance-gap-after.csv) · [Local-veto results](lab/local-veto-results.csv)

![The same old approval and Start: the earlier gate starts, while Doorline waits for a new approval.](assets/replay-at-a-glance.png)

[Watch the three-step replay](assets/doorline-quick-replay.gif) · [Inspect the event-by-event replay](assets/doorline-replay.gif)

The replay shows accepted commands in the simulator, not physical motion.

## Drawerrr evaluation

The public evaluation entry point is [`evaluation/mobility_adapter.py`](evaluation/mobility_adapter.py).
It screens a synthetic planned action before commit; a `proceed` is not an actuator command
or a Doorline permit. The original restart gate and independent receiver veto are unchanged.

| Check | Result | Scope |
|---|---:|---|
| Drawerrr public mobility cases | 48/48 | 37/37 hazard responses, 11/11 safe proceeds |
| Doorline-native restart fixtures under the same harness | 6/6 | 4 blocks, 2 valid separate Starts, two timing profiles |
| Python unit tests | 75/75 | 66 original plus 9 additional tests, with 3,000 boundary assertions |
| Native matched regression traces | 10/10 and 12/12 | Sensor-age threshold and receiver-veto traces respectively |

[Exact revisions, commands and caveats](evaluation/README.md) · [Machine-readable results](evaluation/results.json)

## What the gate changes

1. A fault blocks Start. Enough fresh clear samples make a new recovery eligible.
2. An operator acknowledges **that recovery**, not the whole incident. A renewed fault cancels the recovery identifier.
3. A later Start and a current decision lease are necessary to activate the simulated consumer. Acknowledgement by itself never starts it.

The gate sees timestamped observations and operator events; it does not know whether the downstream target is a vacuum, cart or training simulator. The supplied consumer is virtual. A real adapter would need exclusive ownership of its command path, a trustworthy monotonic time base and a verified stop policy.

## Same input, different decision

| Scenario | Earlier gate | Doorline |
|---|---:|---:|
| Nominal approval followed by Start | 1 | 1 |
| Delayed approval after a second obstruction | 1 | 0 |
| Four other refusal scenarios | 0 each | 0 each |

Counts are Starts accepted by the simulated receiver; both timing profiles agreed. In the separate reapproval trace shown above, the old approval is rejected, a current approval arms the gate without movement, and the next independent Start is accepted.

The simulator uses the same public interface as the replay: input events → Gate → decision and lease → simulated consumer. The drawing reads these states rather than implementing another policy.

## A new clear reading cannot erase a sensor outage

The preceding Doorline revision could retain an already accepted approval across a sensor
timeout if a fresh clear frame arrived with (or just before) Start. The frame was fresh;
the approval relied on a period of clearance that was no longer continuous. The corrected
gate checks the **previous** capture time before allowing Start. At the freshness deadline
it raises a new operator alert and waits for fresh recovery evidence and a new approval.

| Trace, run under both profiles | Previous revision | Corrected gate |
|---|---|---|
| Clear frame and Start 1 ms before expiry | Starts | Starts |
| Clear frame and Start at or 1 ms after expiry | Starts | Waits |
| Clear frame at expiry, Start on the next event | Starts | Waits |
| New authorization after the outage | Started too early | Starts only after fresh approval and separate Start |

The same traces produced **8 premature Starts before the fix and 0 after**.
The two no-timeout controls still start. In both recovery traces the corrected gate
records a new simulated alert and later accepts a separate Start after reapproval.
This does not establish real notification delivery or braking.

## If the stop message never arrives

The application and the receiver do not always know the same thing. If the application sends Stop but that message is lost, its previously issued Start can still arrive before the lease expires. The application-only receiver in this repo demonstrates the failure.

`LocallyGuardedBase` is a second, optional receiver for a deployment in which the actuator has a separate trusted local observation path. A local blockage or expired local observation forces the receiver idle without waiting for the application. After that path reports clear again, requests backed by a pre-clearance approval are still refused. The receiver compares when the operator **issued** approval, not when the application received it.

| Matched trace | Application-only receiver | With local veto |
|---|---|---|
| Stop lost; queued Start arrives | Starts | No Start |
| Stop lost during an active lease | Remains active at the checkpoint | Inactive |
| Old approval arrives after local clearance | Starts | No Start |
| Local observations stop, app keeps renewing | Remains active at the checkpoint | Inactive |
| Nominal / new handoff after blockage | Starts | Starts with current approval |

Each trace was run under two profiles. These are virtual receiver states. There is no measured network, sensor, motor stop, or operator notification. If both observation paths miss an obstacle, the local veto cannot detect it.

## Run the tests

    python compare.py
    python -m lab.clearance_gap --verify
    python -m lab.variants --seed 20261219 --profiles 128
    python -m lab.local_veto --verify
    python -m unittest lab.test_local_veto
    cd candidate
    python -m unittest discover -s tests -v

The first command reproduces the paper's 12 matched comparisons. The third runs 1,664 synthetic trials across 13 event patterns and 128 sampled profiles. It varies timing settings, sample arrival gaps, capture lag and session IDs. An exact duplicate decision neither stops nor renews an already accepted permit. Two negative controls make the limits explicit: a false clearance can authorize Start, and a dropped stop can leave the consumer active until lease expiry. [Sweep output](lab/variant-results.json).
The sensor-gap command verifies 10 matched synthetic traces. To rerun the before
column, check out [the previous revision](https://github.com/dbwls99706/doorline/tree/2e99d7d2c21c4fa77a3fdbdef8e584b362be67df) separately and pass its directory as
`--engine-root` instead of `--verify`. See the [before output](lab/clearance-gap-before.csv).

## Use a different trace

From the repository root:

    python -m candidate.replay --profile candidate/profiles/alternate.json --session 1 --events candidate/fixtures/alternate-reapproval.jsonl

Copy the profile and fixture to try a different sensor update rate or a delayed approval. The profile requires all four timing/count settings; it has no hidden operating defaults. See the [event contract](docs/events.md).

To regenerate the GIF, install Pillow and run the renderer below. It uses DejaVu Sans; pass a font directory with the font-dir option if needed. The replay and tests themselves require only Python 3.10+.

    python -m lab.render_replay
    python -m lab.render_summary

## Use the gate in another simulator

Install locally with the command below. The import exposes Gate, Profile,
Decision and a software-only consumer. It has no runtime dependencies; the
device adapter supplies the observations and decides how to enforce a permit.

    python -m pip install .

Then instantiate the same gate with your own explicit profile and trusted session:

    from doorline_interlock import Gate, Profile
    gate = Gate(Profile.load("your-profile.json"), session=17)

The session value above is only an example. A real adapter needs a non-reused
session identifier and an independently enforced stop and lease boundary.
The optional local-veto prototype is exported as `LocallyGuardedBase`. It requires an explicit local freshness budget and a distinct observation path; feeding it a copy of the application result is not independent.

## What this cannot prove

No physical device or sensor was used. A false but fresh clear reading can pass. Without a valid local hold signal, a lost Stop is indistinguishable from silence before the lease deadline. Commands outside this gate are not blocked. The tests do not establish stopping distance, functional-safety certification, or coverage of every event sequence.

The paper records the use of AI assistance.
