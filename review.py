import csv
import re

from engine import stamp


def normalize(x):
    return x.lower().translate(
        str.maketrans(
            "红蓝绿颜别录学动签钱国产长讲门后礼", "紅藍綠顏別錄學動簽錢國產長講門後禮"
        )
    )


def search(rows, db, mode, near, merge, duration, custom=""):
    terms = []

    def add(group, category, keys):
        for k in keys:
            if not k.strip():
                continue
            terms.append((k, group, category))
            if near:
                for alias in ("近音候選", "拼寫候選"):
                    terms.extend(
                        (w, group, alias + " → " + k)
                        for w in db.get(alias, {}).get(k, [])
                        if w.strip()
                    )

    if custom.strip():
        add("搜尋", "自訂", re.split("[,，、]", custom))
    else:
        if mode != "egg":
            for cat, keys in db["cut"].items():
                add("cut", cat, keys)
        if mode != "cut":
            add("egg", "一般", db["egg"])
    chars = []
    locations = []
    for i, row in enumerate(rows):
        if i and row["a"] - rows[i - 1]["b"] > 1.5:
            chars.append("|")
            locations.append(None)
        words = row.get("words") or [[row["a"], row["b"], row["text"], 1]]
        for a, b, w, _ in words:
            for c in normalize(w):
                chars.append(c)
                locations.append((i, a))
    txt = "".join(chars)
    seen = set()
    hits = []
    for k, g, cat in sorted(terms, key=lambda t: -len(t[0])):
        k = k.strip()
        pattern = r"\s*".join(map(re.escape, normalize(k).split()))
        if re.match("[a-zA-Z]", k):
            pattern = r"(?<![a-z0-9])" + pattern
        if re.search("[a-zA-Z]$", k):
            pattern += r"(?![a-z0-9])"
        for match in re.finditer(pattern, txt):
            p = match.start()
            if not locations[p] or p in seen:
                continue
            seen.add(p)
            i, t = locations[p]
            hits.append(
                dict(
                    t=t,
                    i=i,
                    k=k,
                    tag=g + " · " + cat,
                    id=f"{t:.3f}|{normalize(k)}",
                    a=max(0, t - 30),
                    b=min(duration, t + 30),
                )
            )
    return combine(hits, merge)


def combine(hits, merge):
    groups = []
    for h in sorted(hits, key=lambda x: x["t"]):
        if merge and groups and h["a"] <= groups[-1]["b"] + 0.00001:
            groups[-1]["items"].append(h)
            groups[-1]["b"] = max(groups[-1]["b"], h["b"])
        else:
            groups.append(dict(a=h["a"], b=h["b"], items=[h]))
    return groups


def export(path, source, groups, marks, merge, only):
    if only:
        groups = combine(
            [h for g in groups for h in g["items"] if marks.get(h["id"]) == "標記"],
            merge,
        )

    def safe(v):
        return "'" + v if v.startswith(("=", "+", "-", "@")) else v

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "來源",
                "開始時間",
                "結束時間",
                "開始秒",
                "結束秒",
                "關鍵字",
                "逐筆判斷",
                "命中秒",
            ]
        )
        for g in groups:
            items = g["items"]
            writer.writerow(
                [
                    safe(source),
                    stamp(g["a"]),
                    stamp(g["b"]),
                    round(g["a"], 3),
                    round(g["b"], 3),
                    safe(" / ".join(h["k"] for h in items)),
                    " / ".join(marks.get(h["id"], "待審") for h in items),
                    " / ".join(str(h["t"]) for h in items),
                ]
            )


def srt(rows):
    return "".join(
        f"{i}\n{stamp(r['a']).replace('.', ',')} --> {stamp(r['b']).replace('.', ',')}\n{r['text']}\n\n"
        for i, r in enumerate(rows, 1)
    )
