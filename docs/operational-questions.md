# Questions about changing data

These three proposed questions extend the [six original questions](agent-comparison.md#questions-as-asked). They use Harbor's separate revolving credit example. The same company name can occur in both datasets, so keep this example separate from the corporate portfolio.

## Q7. Payment history

For Alba Components Inc's revolving line FC, how much principal was outstanding and how much of the commitment was undrawn at 09:30, 10:30, and 11:30 UTC on January 2, 2026? Use what was known at each time. Explain each change and reconcile the ending principal with the opening principal.

## Q8. Corrected ownership

Which group carried Alba Components Inc's line FC at the December 31, 2025 close, based on records known at 23:59:59 UTC that day? Recalculate the same close using information known by 08:00 UTC on January 3, 2026. How did the outstanding principal attributable to FC change for each affected group and for the groups combined?

## Q9. Incomplete data

At the January 31, 2026 close, what balance can you verify for servicing account ANorth? Can you verify the current gross exposure of each corporate group? Explain what the available evidence supports and what remains uncertain.

## Conditions for a comparison

Use the same business records, identities, reporting cutoffs, and source events for each architecture. Give each agent only the question text without the heading, its authorized interface, and the appropriate population. Before testing, verify that authorized native readers can see the source journals as well as the original records. Keep private simulator files, test setup, reference answers, and other agents' traces outside its workspace.

The [operational example](operational.md) exercises the payment, historical correction, and delayed source separately. Score the ability to retrieve the original issued report separately from the Q8 calculation. For Q9, hold the source behind at the same point in every run. Check which interfaces expose evidence of source progress. Score the visibility of that evidence separately and allow an explicit statement of uncertainty when the data cannot establish freshness. Measure recovery separately after the source catches up.

These are question drafts. The warehouse implementations would need equivalent event histories, close records, and source progress before a comparison. No scores from the original six questions carry over to this set.
