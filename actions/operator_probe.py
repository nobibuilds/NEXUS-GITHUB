"""Read-only metrics for a mission checkpoint."""
import psutil
from core import outcome


def probe(parameters, player=None):
    cpu = psutil.cpu_percent(interval=.15)
    ram = psutil.virtual_memory().percent
    if not (0 <= cpu <= 100 and 0 <= ram <= 100):
        return outcome.failed("operator_probe", "No valid system sample")
    return outcome.done("operator_probe", verified=True, evidence=f"CPU {cpu}% RAM {ram}%")


TOOL = {"name": "operator_probe", "handler": probe,
        "description": "Take one local CPU and RAM sample for a desktop mission.",
        "parameters": {"type": "OBJECT", "properties": {}}}
