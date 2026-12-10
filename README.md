# Route Studio

Route Studio is a Streamlit decision-support app for single-depot capacitated vehicle routing. Upload a VRPLIB CVRP file with `EUC_2D` distances, optimize it, and inspect the routes, stop sequence and vehicle loads. Run a separate scenario to compare changes in vehicle capacity or fleet availability.

## Run locally

Open the project folder in VS Code and use its terminal with Python 3.12.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`. Open [localhost:8501](http://localhost:8501) and upload a compatible `.vrp` file. The app also includes a generated demo with a two-second preview.

## Run the solver without a browser

```sh
python -m cvrp path/to/instance.vrp
python -m cvrp path/to/instance.vrp --capacity 780 --fleet-limit 30
```

The first command uses the same settings as the uploaded benchmark in the app. The optional flags `--capacity`, `--fleet-limit`, `--seconds` and `--seed` let you run separate experiments. The CLI returns JSON with complete depot-to-depot routes, distance, route metrics, validation status, elapsed optimization time and the time at which the best solution was found.

## How it works

1. Parse the uploaded node IDs, coordinates, demands, depot and capacity.
2. Build the distance matrix inside the optimization timer. Each edge is rounded independently with `floor(hypot(dx, dy) + 0.5)`.
3. Merge compatible route endpoints with Clarke–Wright savings. When an optional fleet limit is tight, best-fit packing can construct a starting plan.
4. Improve the plan with 2-opt, relocate, swap and tail exchange. A seeded remove-and-reinsert phase explores nearby plans, periodically returning to the best incumbent.
5. Independently validate the final result using the original coordinates and node IDs. Verify both depot legs, exactly-once customer coverage, route loads, fleet limits and total distance.

Benchmark runs start afresh with original capacity, unrestricted fleet, seed 42 and a maximum of 30 seconds. Each run reports its actual elapsed time. Since the stopping rule is elapsed time, different machines can reach different iterations even with seed 42. The method is heuristic and provides no optimality certificate. A search that fails to find a feasible plan reports undetermined feasibility unless a capacity bound proves infeasibility.

## Deploy on Streamlit Community Cloud

Push the source to a public GitHub repository. Keep instructor inputs, the local development record, private logs and virtual environments outside Git. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/), select the repository and branch `main`, set the main file to `app.py`, and select Python 3.12 in Advanced settings. [Official deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
