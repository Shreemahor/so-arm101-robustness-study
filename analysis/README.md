# Reproduce the results

The recorded motions completed **16 of 30** lateral attempts and **12 of 30** top-down attempts. The exact paired comparison gave p = 0.219. Both methods succeeded at center every time and failed every time at 10 mm right. The five-position test gave p = 0.00035.

![Success counts by position](Charts/02-Position.png)

## Run locally

From the repository root, with Python 3.13 in a fresh virtual environment, run

~~~sh
python -B analysis/verify.py
python -m pip install -r analysis/requirements.txt
python -B "analysis/Analysis Scripts/rebuild.py"
~~~

The first command needs only Python. It checks the schedule, measurements, timing counts and six video checksums. The last command regenerates the tables, figures and [offline viewer](Start.html). Open the downloaded HTML file in a browser. No robot, camera, GPU or machine learning model is required.

## Explore

| Question | Chart | Data |
|---|---|---|
| Which motion completed more drops? | [Full task](Charts/01-Full-task.png) | [Matched attempts](Processed%20Data/Pairs.csv) |
| How did the mark matter? | [Position](Charts/02-Position.png) | [Rates and intervals](Processed%20Data/Rates.csv) |
| What happened after pickup? | [Stages](Charts/03-Stages.png) | [Paired tests](Processed%20Data/Paired%20tests.csv) |
| What did the operator see? | [Failure modes](Charts/04-Failures.png) | [Counts](Processed%20Data/Outcomes.csv) |
| When did release failures occur? | [Blocks](Charts/05-Blocks.png) | [Retention](Processed%20Data/Retention.csv) |
| Do retries change the conclusion? | [Sensitivity](Charts/06-Sensitivity.png) | [Alternative counts](Processed%20Data/Sensitivity.csv) |

[Methods and limitations](Methods.md) · [Calculation details](Reproduce.md) · [Original trial data](../data/README.md)
