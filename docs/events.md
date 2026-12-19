# Event contract

The adapter supplies a non-reused positive session ID and defines what it means for its guarded zone to be clear. The gate does not read a camera, command motors or discover an operating profile on its own.

| Input | Meaning |
|---|---|
| now_ms | Strictly increasing event-processing time on the shared monotonic time base. |
| sample | seq, captured_ms, clear. Sequence and capture time must advance. The boolean refers to the guarded predicate, not a device type. |
| ack | session, incident, recovery_generation, issued_ms. The operator must see the eligible generation before issuing the acknowledgement. |
| start | session, id, issued_ms. A separate request issued after the gate accepts the acknowledgement. |
| poll_ms | A replay-only row that queries the virtual consumer, without stepping the gate. |

Each input line is a JSON object. For example:

    {"now_ms":1,"sample":{"seq":1,"captured_ms":1,"clear":false}}

Events use logical milliseconds and trusted identities. The frame of reference for sensing, actor identity and clock distribution must be validated in the deployment. The demo data does not establish timing requirements for a device.

The required profile is a closed JSON object with max_sensor_age_ms, lease_ms, recovery_samples and max_start_age_ms. Values are positive integers; the lease cannot exceed the sensor age bound. The replay rejects incomplete or malformed profiles rather than substituting fixture defaults.

Decision order protects the consumer **after it has received a newer decision**. The simulated consumer expires leases even if no new decisions arrive when polled with advancing time. A real implementation needs an independently scheduled watchdog and measured end-to-end behavior. Do not substitute the emulator for an emergency stop.

An exact repeat of the latest accepted decision is ignored, including after expiration. It cannot refresh the deadline or issue another Start. A conflicting payload at the same revision still clears the lease.

After acknowledgement, the consumer is still idle until a separate Start. If the previous capture reaches the freshness deadline, a newly delivered clear sample does not preserve the approval. The gate opens a new incident even when that sample arrives without Start, and does not count the triggering sample toward recovery. Subsequent advancing, fresh clear samples and acknowledgement are required. This rule uses observation age at gate processing time, not inferred scene motion.

## Optional local receiver

`LocallyGuardedBase.observe(now_ms=..., captured_ms=..., clear=...)` receives an independent local observation on the receiver's clock. It defaults to held on boot, requires strictly advancing capture times, and becomes held when observations go stale. A late reading captured on or before the hold cannot release it. A new current clear reading releases the local veto but does not authorize Start.

The receiver uses Gate's `operator_issued_ms` (trusted operator issuance time, not application receipt) and requires it to be strictly after local clearance. It still applies the session, revision, freshness, lease and separate-Start checks of the original receiver. Only the guarded route may actuate; a real adapter must prioritize a simultaneous local hold over a command, schedule the independent watchdog, deliver the local fault to the application for recovery, and validate authority, notification and physical stopping separately.
