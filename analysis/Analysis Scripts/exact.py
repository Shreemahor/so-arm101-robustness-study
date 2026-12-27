"""Small-sample estimates and two-sided exact comparisons."""
from collections import Counter
from itertools import permutations, product
from math import comb, sqrt
from statistics import NormalDist


def wilson(x, n):
    z = NormalDist().inv_cdf(.975)
    center = (x + z*z/2) / (n + z*z)
    half = z * sqrt(x*(n-x)/n + z*z/4) / (n + z*z)
    return max(0, center-half), min(1, center+half)


def matched(pairs, outcome):
    cell = Counter((outcome(a), outcome(b)) for a, b in pairs)
    u, v = cell[True, False], cell[False, True]
    n = u+v
    p = min(1., 2*sum(comb(n,i) for i in range(min(u,v)+1)) / 2**n)
    return cell[True, True], u, v, cell[False, False], p


def fisher(a, n, b, m):
    # Probability ordering, conditional on the two margins.
    x = a+b
    def weight(i):
        return comb(n,i)*comb(m,x-i)
    support = range(max(0,x-m), min(n,x)+1)
    return sum(weight(i) for i in support if weight(i)<=weight(a)) / comb(n+m,x)


def signflip(deltas):
    observed = abs(sum(deltas))
    return sum(abs(sum(x*y for x,y in zip(signs,deltas)))>=observed
               for signs in product((-1,1), repeat=len(deltas))) / 2**len(deltas)


def spatial(blocks):
    """Relabel the five whole pairs within each block, preserving both outcomes."""
    def statistic(totals):
        return sum(x*x for x in totals)
    observed = statistic(map(sum,zip(*blocks)))
    dp = {(0,)*5: 1}
    for row in blocks:
        moves = Counter(permutations(row))
        nxt = Counter()
        for totals, ways in dp.items():
            for move, freq in moves.items():
                # Symmetry permits sorting since every next permutation is counted.
                key = tuple(sorted(a+b for a,b in zip(totals,move)))
                nxt[key] += ways*freq
        dp = nxt
    assert sum(dp.values()) == 120**len(blocks)
    return sum(n for v,n in dp.items() if statistic(v)>=observed) / sum(dp.values())
