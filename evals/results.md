## Reading

| Layout | Invoices | Read right | Approved | Approved with an error |
|---|---|---|---|---|
| A | 40 | 40 | 40 | 0 |
| B | 40 | 40 | 40 | 0 |
| C | 40 | 40 | 40 | 0 |
| D (never seen) | 40 | 0 | 0 | 0 |
| E (never seen) | 40 | 40 | 40 | 0 |
| F (never seen) | 40 | 0 | 0 | 0 |

## One wrong character

| Field misread | Caught |
|---|---|
| supplier | 120/120 |
| ruc | 120/120 |
| number | 120/120 |
| date | 120/120 |
| subtotal | 120/120 |
| tax | 120/120 |
| total | 120/120 |
| line amount | 120/120 |

## Right value, wrong field

| Mix-up | Caught |
|---|---|
| supplier takes the customer | 120/120 |
| date takes the due date (layout C) | 40/40 |
| total takes the subtotal | 115/115 |
| tax takes a line amount | 120/120 |
| number takes another code on the page | 0/120 |
| one line is skipped | 120/120 |
