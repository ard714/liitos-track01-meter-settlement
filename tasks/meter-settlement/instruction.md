# Restore reliable settlement after a billing migration

A billing office imported meter ledgers from an older service. Some receipts were accepted without posting the full change. Later bills sometimes caught up, leaving the correct total charged to the wrong receipts. Some payments have already reached the bank. The office needs to resume work without rewriting the audit trail or charging twice.

Repair the Python command-line worker in /work/close.py. The operator supplies an initialized SQLite ledger. Use contract.md for the command interface, import rules, time limits, storage and settlement service. The billing calculation and public file formats must remain compatible. Only close.py will be collected.

A successful apply must leave the ledger reconciled and include the new receipt, current bills, signed adjustments and required settlement state. The import and incoming posting must succeed or fail together. Matching retries preserve the original posting. Reject conflicting IDs, invalid readings and failed database writes with a nonzero exit, no partial changes and no external requests. A rejected new ID can be reused. The deliver command must also recover an imported ledger on its own.

Settle each original posting and each required repair exactly once in effect, preserving the amounts attributable to each receipt. Follow the service order even when an earlier response is missing. A successful apply, including a retry, and a deliver must attempt outstanding work. A committed apply exits zero even during an outage.

A process may stop at any moment. The bank can process a payment before its reply arrives. While one caller waits for a response, another valid correction must still commit within the posting deadline. Concurrent commands must leave a result consistent with a serial order. Recovery should require no manual edits. The worker runs offline apart from the local service.
