# Evaluation report (2026-12-17 17:55)

## Summary

| System | Pass | Fact recall | Citations | Avg seconds | Avg calls |
|---|---|---|---|---|---|
| rag | 13/17 | 87% | 91% | 4.9 | 2.2 |
| agent | 14/17 | 97% | 95% | 8.8 | 4.7 |

## By question type

| Question type | rag recall | agent recall |
|---|---|---|
| lookup | 85% | 100% |
| list | 100% | 100% |
| history | 100% | 100% |
| conflict | 50% | 100% |
| summary | 67% | 50% |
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
| marketing | agent | no | 100% |  |
| sinhala_due | rag | yes | 100% |  |
| sinhala_due | agent | yes | 100% |  |
| done_tasks | rag | yes | 100% |  |
| done_tasks | agent | yes | 100% |  |
| not_started | rag | yes | 100% |  |
| not_started | agent | yes | 100% |  |
| deadlines | rag | yes | 100% |  |
| deadlines | agent | no | 100% |  |
| beta_why | rag | yes | 100% |  |
| beta_why | agent | yes | 100% |  |
| blocker_reason | rag | yes | 100% |  |
| blocker_reason | agent | yes | 100% |  |
| bkash_status | rag | yes | 100% |  |
| bkash_status | agent | yes | 100% |  |
| conflict | rag | no | 50% | in progress |
| conflict | agent | yes | 100% |  |
| summary | rag | no | 67% | lankapay, priya |
| summary | agent | no | 50% | lankapay, 2026-12-17, priya |
| budget | rag | yes | 100% |  |
| budget | agent | yes | 100% |  |
| ceo | rag | yes | 100% |  |
| ceo | agent | yes | 100% |  |
