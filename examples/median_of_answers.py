"""A subnet's own rule, as an example: take the median of the answers that arrived.

Point a scenario at this file with:

    validator:
      protocol: plugin
      plugin: ../examples/median_of_answers.py

The path is read relative to the scenario file first, then from the working directory.
"""


def consensus(stakes, answers):
    xs = sorted(answers.values())
    if not xs:
        return 0.5
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2
