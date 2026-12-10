"""A team's own rule, loaded by the plugin protocol: median of answers that arrived."""


def consensus(stakes, answers):
    xs = sorted(answers.values())
    if not xs:
        return 0.5
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2
