def _search(c, i, m, p, t, nm, memo):
    key = (tuple(c), i, m, p, t)
    v = memo.get(key)
    if v is not None:
        return v
    while i < 34 and c[i] == 0:
        i += 1
    if i == 34:
        te = min(t, 4 - m - nm)
        return 8 - 2 * (m + nm) - max(0, te) - p
    best = 8
    ci = c[i] - 1
    c[i] = ci
    if ci >= 2:
        c[i] = ci - 2
        best = min(best, _search(c, i, m + 1, p, t, nm, memo))
        c[i] = ci
    if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
        c[i + 1] -= 1
        c[i + 2] -= 1
        best = min(best, _search(c, i, m + 1, p, t, nm, memo))
        c[i + 1] += 1
        c[i + 2] += 1
    if ci >= 1:
        if p == 0:
            c[i] = ci - 1
            best = min(best, _search(c, i, m, 1, t, nm, memo))
            c[i] = ci
        if m + nm + t < 4:
            c[i] = ci - 1
            best = min(best, _search(c, i, m, p, t + 1, nm, memo))
            c[i] = ci
    if m + nm + t < 4 and i < 27 and i % 9 <= 7:
        if c[i + 1]:
            c[i + 1] -= 1
            best = min(best, _search(c, i, m, p, t + 1, nm, memo))
            c[i + 1] += 1
        if i % 9 <= 6 and c[i + 2]:
            c[i + 2] -= 1
            best = min(best, _search(c, i, m, p, t + 1, nm, memo))
            c[i + 2] += 1
    best = min(best, _search(c, i + 1, m, p, t, nm, memo))
    c[i] = ci + 1
    memo[key] = best
    return best


def _normal(c, melds):
    memo = {}
    v = _search(list(c), 0, 0, 0, 0, int(melds), memo)
    if melds == 0:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x >= 1)
        chi = 6 - pairs + max(0, 7 - kinds)
        term = (0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33)
        tk = sum(1 for i in term if c[i])
        tp = any(c[i] >= 2 for i in term)
        v = min(v, chi, 13 - tk - (1 if tp else 0))
    return v


def shanten(counts, melds=0):
    c = tuple(int(x) for x in counts)
    tot = sum(c) + 3 * melds
    if tot == 13:
        return _normal(c, melds)
    if tot == 14:
        best = 8
        for i in range(34):
            if c[i]:
                l = list(c)
                l[i] -= 1
                best = min(best, _normal(tuple(l), melds))
        return best
    return _normal(c, melds)


def after_discard(counts, tile, melds=0):
    l = list(int(x) for x in counts)
    l[int(tile)] -= 1
    return _normal(tuple(l), melds)


def waits(counts, melds=0):
    out = []
    if _normal(tuple(int(x) for x in counts), melds) != 0:
        return out
    for i in range(34):
        if counts[i] >= 4:
            continue
        c = list(int(x) for x in counts)
        c[i] += 1
        if _normal(tuple(c), melds) == -1:
            out.append(i)
    return out
