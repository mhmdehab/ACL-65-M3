"""Plot saved classifier results without rerunning or changing the evaluation.

Usage: .venv/Scripts/python.exe scripts/plot_intent_confusion.py
"""
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "driver_season_summary": "Driver points / wins",
    "driver_podiums": "Driver podiums",
    "constructor_season_points": "Constructor points",
    "teammate_head_to_head": "Teammate comparison",
    "race_podium": "Race podium",
    "grid_finish_gains": "Grid-to-finish gains",
    "fastest_pit_stops": "Pit-stop durations",
    "season_drivers": "Season drivers",
    "out_of_scope": "Out of scope",
    "podium_prediction": "Podium prediction",
    "clarification": "Clarification",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, default=ROOT / "evaluation/results/stage4/heldout-v1/metrics.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "evaluation/figures/heldout-v1")
    args = parser.parse_args()
    results = json.loads(args.metrics.read_text(encoding="utf-8"))["results"]
    panels = []
    for key, title in (("rules", "Rule-based"), ("embeddings", "MiniLM embeddings")):
        result = results[key]
        cm = result["confusion_matrix"]
        values = np.array([[cm["counts"][row][col] for col in cm["columns"]] for row in cm["rows"]])
        panels.append((title, result, cm, values))
    maximum = max(int(panel[3].max()) for panel in panels)
    fig, axes = plt.subplots(1, 2, figsize=(18, 9), layout="constrained")
    for ax, (title, result, cm, values) in zip(axes, panels):
        heatmap = ax.imshow(values, cmap="Blues", vmin=0, vmax=maximum, aspect="equal")
        ax.set_xticks(range(len(cm["columns"])), [LABELS.get(x, x) for x in cm["columns"]], rotation=55, ha="right", fontsize=9)
        ax.set_yticks(range(len(cm["rows"])), [LABELS.get(x, x) for x in cm["rows"]], fontsize=9)
        ax.set_xlabel("Predicted intent", labelpad=12)
        ax.set_ylabel("Actual intent")
        ax.set_title(f"{title}\nAccuracy: {result['accuracy']:.2%}  |  Correct: {result['correct']}/{result['n']}  |  Clarifications: {result['clarifications']}", fontsize=12, pad=16)
        for row, col in np.ndindex(values.shape):
            value = int(values[row, col])
            ax.text(col, row, str(value), ha="center", va="center", fontsize=10,
                    color="white" if value > maximum / 2 else "#25364a")
        ax.set_xticks(np.arange(-.5, values.shape[1], 1), minor=True)
        ax.set_yticks(np.arange(-.5, values.shape[0], 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=1)
        ax.tick_params(which="minor", bottom=False, left=False)
        for spine in ax.spines.values():
            spine.set_visible(False)
    fig.suptitle("Intent classification — original held-out evaluation\n60 questions · 6 per intent · results predate recent classifier fixes", fontsize=17)
    fig.colorbar(heatmap, ax=axes, shrink=.65, label="Number of questions", ticks=range(maximum + 1))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "pdf"):
        path = args.output_dir / f"confusion-matrices.{extension}"
        fig.savefig(path, dpi=220, bbox_inches="tight")
        print(path)
    plt.close(fig)


if __name__ == "__main__":
    main()
