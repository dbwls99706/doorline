# Doorline

The doorway clears. An operator approves a restart. Before the approval arrives, the doorway is blocked again. When it clears a second time, does the first approval still count?

In the earlier gate it did: both clearances belonged to the same incident. Doorline gives each recovery its own identifier. A second obstruction invalidates the first recovery, so its approval cannot arm the gate. An approval for the new recovery can arm it, but starting still takes a separate request.

[Read the paper](docs/doorline.pdf) · [View the matched results](results.csv)

![Excerpt from the two software replay logs. At virtual time 10 ms the earlier gate accepts one Start; Doorline accepts zero.](assets/replay.png)

## Reproduce the comparison

    python compare.py
    cd candidate
    python -m unittest discover -s tests -v

Requires Python 3.10 or newer. The script runs six synthetic scenarios under two timing profiles against both implementations. The previous gate starts once after the delayed approval under each profile; Doorline does not start. The nominal trace starts once in both versions.

To inspect what happens after a new acknowledgement arrives:

    python replay.py --profile profiles/demo.json --session 1 \
      --events fixtures/demo-reapproval.jsonl

## Boundary

The traces exercise software only. Nothing connects to a vacuum, Home Assistant or a physical sensor. The sink counts accepted Start commands; it does not measure motion or braking. A fresh but incorrect sensor reading can still pass, and commands outside the modeled path are not blocked.

The paper records the use of AI assistance.
