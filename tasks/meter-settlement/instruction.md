# Restore reliable settlement after billing corrections

The billing team can see an adjustment on a meter account while the settlement service has no matching record. Retries after an outage have also produced inconsistent totals. Repair the command-line worker in /work/close.py. Keep the supplied billing calculation and file formats compatible. See contract.md for commands, limits, storage and the gateway API. The operator supplies an initialized ledger.

For each valid apply, record the new receipt, current bills, signed adjustments and required settlement state together. A matching retry must leave the original posting intact. Reject conflicting receipt IDs, invalid readings and failed database writes with a nonzero exit and no partial posting or external request for that rejected update. A failed ID can be used again. A successfully committed apply exits zero even if the service cannot be reached.

Every update that changes bills needs exactly one effective settlement with its original signed changes. A later correction must never alter a prior settlement. Send nothing for an unchanged account batch. Respect receipt commit order, including when an earlier delivery is uncertain. A request may have taken effect even if its response never arrived. A process can stop at any time.

Successful applies, including retries, and the deliver command must try to clear outstanding work. Recovery should need no manual edits. The service may be unavailable or slow. While it is withholding a reply, another process must still be able to commit a correction within the posting deadline. Concurrent callers must preserve both postings and produce results consistent with a serial order.

Only close.py will be collected. The worker runs offline apart from the local service.
