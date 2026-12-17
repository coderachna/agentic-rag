# Evaluation report (2026-12-17 18:48)

## Summary

| System | Pass | Fact recall | Citations | Avg seconds | Avg calls |
|---|---|---|---|---|---|
| rag | 14/18 | 88% | 92% | 8.1 | 2.1 |
| agent | 18/18 | 100% | 96% | 33.7 | 5.7 |

## By question type

| Question type | rag recall | agent recall |
|---|---|---|
| lookup | 85% | 100% |
| list | 100% | 100% |
| history | 100% | 100% |
| conflict | 75% | 100% |
| summary | 67% | 100% |
| unanswerable | 100% | 100% |

## Every question

| Question | System | Pass | Recall | Missing |
|---|---|---|---|---|
| goal | rag | no | 67% | 50,000 |
| goal | agent | yes | 100% |  |
| owner_lankapay | rag | yes | 100% |  |
| owner_lankapay | agent | yes | 100% |  |
| task_count | rag | yes | 100% |  |
| task_count | agent | yes | 100% |  |
| team | rag | no | 0% | priya, aman, kabir, rachna |
| team | agent | yes | 100% |  |
| rails | rag | yes | 100% |  |
| rails | agent | yes | 100% |  |
| marketing | rag | yes | 100% |  |
| marketing | agent | yes | 100% |  |
| sinhala_due | rag | yes | 100% |  |
| sinhala_due | agent | yes | 100% |  |
| done_tasks | rag | yes | 100% |  |
| done_tasks | agent | yes | 100% |  |
| not_started | rag | yes | 100% |  |
| not_started | agent | yes | 100% |  |
| deadlines | rag | yes | 100% |  |
| deadlines | agent | yes | 100% |  |
| beta_why | rag | yes | 100% |  |
| beta_why | agent | yes | 100% |  |
| blocker_reason | rag | yes | 100% |  |
| blocker_reason | agent | yes | 100% |  |
| bkash_status | rag | yes | 100% |  |
| bkash_status | agent | yes | 100% |  |
| conflict | rag | no | 50% | in progress |
| conflict | agent | yes | 100% |  |
| conflict_due | rag | yes | 100% |  |
| conflict_due | agent | yes | 100% |  |
| summary | rag | no | 67% | lankapay, priya |
| summary | agent | yes | 100% |  |
| budget | rag | yes | 100% |  |
| budget | agent | yes | 100% |  |
| ceo | rag | yes | 100% |  |
| ceo | agent | yes | 100% |  |
