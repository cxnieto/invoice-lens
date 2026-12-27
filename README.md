# invoice-lens

Reads PDF invoices from Panama into validated data. What adds up is approved. What it can't prove goes to a review page with the reason, instead of ending up wrong in a spreadsheet.

![Review page](docs/review.png)

## How it works

```mermaid
flowchart LR
    pdf[PDF] --> text[Text with columns]
    text --> rules[Rules]
    rules --> c1{Checks}
    c1 -- pass --> ok([Approved])
    c1 -- fail --> llm[Model<br/>optional]
    llm --> c2{Same checks}
    c2 -- pass --> ok
    c2 -- fail --> person([Review page])
    person --> c2
    ok --> csv[CSV]
```

Rules go first because they are free, instant and always give the same result. The model only sees what the rules couldn't solve, along with the list of problems. **Nothing is approved because a model said so:** its answer goes through the same checks, and so does what a person types.

## Checks

- Quantity by price gives the amount of each line, and the lines add up to the subtotal.
- The tax matches the ITBMS rate of each line: 0, 7, 10 or 15% ([DGI](https://dgi.mef.gob.pa/itbms/Itbms.php)).
- Subtotal plus tax is the total, to the cent.
- The RUC has a valid shape and the date is possible.
- Every value is written in the document. If it isn't, it was made up.
- The supplier isn't the customer, and the date isn't the due date.
- There is no other invoice with the same RUC and number.

## Install

Requires Python 3.11+.

```powershell
git clone https://github.com/cxnieto/invoice-lens
cd invoice-lens
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

invoice-lens add C:\Path\To\Invoices
invoice-lens serve
invoice-lens export invoices.csv
```

`add --llm` turns the model on. By default it uses Ollama with `qwen2.5`; `INVOICE_LENS_LLM`, `INVOICE_LENS_LLM_URL` and `INVOICE_LENS_LLM_KEY` change it. With Ollama, invoices don't leave your PC.

## Evaluation

`python evals/run_evals.py` generates 240 invoices with six layouts and a known answer. The rules were written looking only at A, B and C.

| Layout | Read right | Approved | Approved with an error |
|---|---|---|---|
| A, B, C | 120/120 | 120 | 0 |
| E: 1.234,50 numbers, two-line descriptions (never seen) | 40/40 | 40 | 0 |
| D: in English (never seen) | 0/40 | 0 | 0 |
| F: columns in another order (never seen) | 0/40 | 0 | 0 |

The column that matters is the last one. Two of the new layouts defeated the rules, and all 80 invoices went to review instead of being approved wrong.

Then I put errors into correct readings, to see if the checks notice:

| Error | Caught |
|---|---|
| One wrong character in any field | 960/960 |
| Total takes the subtotal, tax takes a line amount, a line is skipped | all |
| Supplier takes the customer, date takes the due date | all |
| Invoice number takes another code on the page | 0/120 |

Full tables in [`evals/results.md`](evals/results.md).

### On paper

With `pip install -e ".[scans]"` it reads scans and photos too, on your PC, through [legible](https://github.com/cxnieto/legible). Sums prove the amounts, but nothing proves who, when and which number. So when one of those was hard to read, the invoice goes to review even if everything adds up.

`python evals/run_scans.py` prints the invoices of layouts A, B, C and E and reads them back:

| Paper | Read right | Approved | Approved with an error |
|---|---|---|---|
| Clean scan | 40/40 | 39 | 0 |
| Crooked photo | 40/40 | 31 | 0 |
| Poor copy, 100 dpi with grain | 25/40 | 32 | 10 |

The 10 errors are all in the name of the supplier, such as "Papeleria" for "Papelería". No amount, RUC, number or date was approved wrong. The paper is simulated by a program.

## Limitations

- **The invoices are synthetic.** I made them, and companies, RUCs and amounts are invented. Real invoices will have layouts the rules don't know, and those will go to review.
- **The invoice number can't be proved.** Arithmetic doesn't cover it, so any other code on the page passes. It is the first field to look at in a review.
- Only the first line of a long description is kept.
- On poor copies the name of a supplier can lose an accent and still be approved. Its RUC does not.
- The model step is tested with fixed replies. With SmolLM2 135M it solved none of the 10 invoices I tried and approved none wrong. I haven't measured a model of a useful size.
- The check digit (DV) of the RUC isn't verified.
- The review page has no login. It is meant to run on your own PC.

## Development

```powershell
pytest -q
ruff check . ; ruff format --check .
python evals/run_evals.py --write
```

## License

MIT
