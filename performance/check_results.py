"""Transforme les résultats JMeter en décision automatique de validation.

JMeter n'échoue pas quand un seuil de performance est dépassé : ce script lit le fichier de résultats
(.jtl, format CSV), calcule le taux d'erreur et le 95e percentile des temps de réponse, et renvoie un
code de sortie non nul si un seuil n'est pas respecté. Le pipeline s'arrête alors avant le déploiement.

Usage : python performance/check_results.py [results.jtl] [--max-error-rate 0.01] [--max-p95-ms 500]
"""

from __future__ import annotations

import argparse
import csv
import math
import sys


def analyse(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("Aucun résultat JMeter")
    times = sorted(int(r["elapsed"]) for r in rows)
    errors = sum(r["success"].lower() != "true" for r in rows)
    return {
        "requests": len(rows),
        "errors": errors,
        "error_rate": errors / len(rows),
        "avg_ms": sum(times) / len(times),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        "max_ms": times[-1],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", nargs="?", default="results.jtl")
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    parser.add_argument("--max-p95-ms", type=float, default=500)
    args = parser.parse_args(argv)

    s = analyse(args.results)
    print(f"Requêtes      : {s['requests']}")
    print(f"Erreurs       : {s['errors']} ({s['error_rate']:.2%}, seuil {args.max_error_rate:.0%})")
    print(f"Temps moyen   : {s['avg_ms']:.0f} ms")
    print(f"P95           : {s['p95_ms']} ms (seuil {args.max_p95_ms:.0f} ms)")
    print(f"Maximum       : {s['max_ms']} ms")

    if s["error_rate"] > args.max_error_rate or s["p95_ms"] > args.max_p95_ms:
        print("Validation des performances échouée", file=sys.stderr)
        return 1
    print("Validation des performances réussie")
    return 0


if __name__ == "__main__":
    sys.exit(main())
