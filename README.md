# Doorline

The doorway clears. An operator approves a restart. Before the approval arrives, the doorway is blocked again. When it clears a second time, does the first approval still count?

In the earlier gate it did: both clearances belonged to the same incident. Doorline gives each recovery its own identifier. A second obstruction invalidates the first recovery, so its approval cannot arm the gate. An approval for the new recovery can arm it, but starting still takes a separate request.

[Read the paper](docs/doorline.pdf) · [View the matched results](results.csv)

![The same old approval and Start: the earlier gate starts, while Doorline waits for a new approval.](assets/replay-at-a-glance.png)

[Watch the three-step replay](assets/doorline-quick-replay.gif) · [Inspect the event-by-event replay](assets/doorline-replay.gif)

The replay shows accepted commands in the simulator, not physical motion.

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

## Run the tests

    python compare.py
    python -m lab.variants --seed 20261219 --profiles 128
    cd candidate
    python -m unittest discover -s tests -v

The first command reproduces the paper's 12 matched comparisons. The second runs 1,664 synthetic trials across 13 event patterns and 128 sampled profiles. It varies timing settings, sample arrival gaps, capture lag and session IDs. An exact duplicate decision neither stops nor renews an already accepted permit. Two negative controls make the limits explicit: a false clearance can authorize Start, and a dropped stop can leave the consumer active until lease expiry. [Sweep output](lab/variant-results.json).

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

## What this cannot prove

No physical device or sensor was used. A false but fresh clear reading can pass. If the newer stop never reaches the consumer, the consumer cannot distinguish that loss from silence before the existing lease deadline. Commands outside this gate are not blocked. The tests do not establish stopping distance, functional-safety certification, or coverage of every event sequence.

The paper records the use of AI assistance.
