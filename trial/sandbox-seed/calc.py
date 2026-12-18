"""A tiny module for trying out agent robots. It has two planted bugs."""


def average(nums):
    """Return the mean of nums. An empty list gives 0.0."""
    return sum(nums) / len(nums)


def percent(part, total):
    """Return part as a percentage of total, e.g. percent(1, 2) == 50.0."""
    if total == 0:
        return 0.0
    return part / total * 10
