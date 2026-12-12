# Buy or Wait? A financial affordability agent

Answers "Can I afford this?" for 250 requests: pay in full, pay partially, use
installments, wait, or don't proceed, while keeping the user's minimum balance
over a 90-day forecast.

Built on the dataset of HackerRank Orchestrate (September 2026), as a learning
and portfolio project after the contest had closed. It was not submitted or
scored by the organisers.

## How it works

```
CSV files ──► data.py ──► evidence.py ──► forecast.py ──► planner.py ──► output.csv
images ──► vision.py ──┘   (messages)     (90 days)       (rank safe plans)
```

The decision is deterministic code. **No AI model runs in the final pipeline.**
The 16 images were read by eye with Claude's help during development, and the
amounts are stored in `agent/image_amounts.json` (keyed by image hash). That file
is hand-transcribed input, not something the code extracts. `agent/vision.py`
has an optional API path for new images, which has never been run.

Written with Claude's assistance. The whole project was built in one session.

- **Recurrence:** rent, bills and subscriptions repeat monthly; groceries,
  transport and dining repeat at their median interval.
- **Caution:** pending credits, bonuses, commissions and freelance payouts are
  not counted as future income.
- **Untrusted input:** messages can only set a fixed set of fields. Instructions
  written inside them have no effect.
- **Ranking:** no spending changes, then lowest total cost, earliest start,
  fewest payments.

## Run

Python 3.10+, no third-party packages. The data is not included; copy it from the
[official starter repository](https://github.com/interviewstreet/hackerrank-orchestrate-september26):

```bash
git clone https://github.com/interviewstreet/hackerrank-orchestrate-september26.git /tmp/orchestrate
cp -r /tmp/orchestrate/dataset .

python3 main.py                        # writes output.csv
python3 main.py --request request_26   # one request
python3 evaluation/main.py             # score on the 25 solved samples
python3 evaluation/validate.py         # rule checks on output.csv
python3 -m unittest discover -s tests
```

On Windows, use `python` instead of `python3`.

## Data

The dataset is not included. It comes from the public HackerRank Orchestrate
starter repository. `output.csv` and `agent/image_amounts.json` are derived from it.

## Results on the 25 solved samples

| Field | Match |
|---|---|
| Recommended method | 22/25 |
| Affordability status | 21/25 |
| Payment plan | 21/25 |
| Earliest full-payment date | 19/25 |
| Spending changes | 21/25 |

Mean error of `amount_safe_to_pay` is 7.0% of the requested amount (median 2.0%).
A balance-only baseline gets the status right on 8/25.

These numbers are **optimistic**: the modelling choices were selected on the same
25 samples, and there is no held-out labelled set.

## Known limitations

- `amount_safe_to_pay` rarely matches the sample value exactly.
- The message parser matches the phrasing found in this dataset (English and
  Indonesian). New phrasing is ignored silently.
- Gig and freelance income: half of the last 90 days' pay is counted as future
  weekly income. This is a judgment call that scored better on the samples, but it
  assumes income nobody has confirmed. Set `irregular_income=0` to turn it off.
- The three remaining method mismatches all say "do not buy" where the sample
  says buy or wait, so the agent still leans cautious.
- Image amounts are a hand-transcribed file (see above).
- A salary message that announces new childcare costs gives no amount, so none
  is added.
- One delivery screenshot crops the delivery charge; the item total is used.
