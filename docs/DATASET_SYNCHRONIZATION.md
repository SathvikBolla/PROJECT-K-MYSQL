# Dataset synchronization

A Government mutation acquires the InnoDB dataset lock, checks the record version, writes the entity and its new revision and appends the audit event in the same transaction. A failure rolls the transaction back. Active projections omit deleted accidents and inactive locations. Both portals read the highest committed MySQL revision.

Government clears older results during refresh and requests spatial cells with the revision used for the summary and chart. Superseded requests are aborted. A stale expected revision returns 409 and triggers a new summary request. The read snapshot keeps totals, cells and revision internally consistent.

Citizen route comparisons pin location selection to the same revision as the 50 m corridor reconstruction. Each route independently counts active matching observations, including manually recorded Government entries. Observation pages use the route ID and revision. A stale observation request returns 409 even if a derived cache still holds that route.

Both portals check the lightweight revision on load, on return to a visible tab and every five seconds while visible. A successful Government write also wakes same-origin tabs with BroadcastChannel. The writer publishes the notice after the server response. The browser rechecks MySQL for the authoritative revision. While navigating, Citizen checks the revision again before publishing a newly reached advisory group. It clears stale evidence, stops playback with a status message and recomputes the route if the selected endpoints still qualify. A withdrawn endpoint is cleared from selection.

[Measured scenario counts and timings](PHASE_3_VERIFICATION.json) and [verification instructions](PHASE_3_HANDOFF.md) refer to the isolated demo.
