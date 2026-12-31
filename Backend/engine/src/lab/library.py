"""Every strategy the lab knows: the recipes written by hand, the ideas found online and the lab's own combinations."""
from lab import data, rules
from lab.recipes import RECIPES

IDEAS = "ideas.json"


def ideas():
    """Saved ideas, each checked again on the way in: a damaged or edited file can't bring in anything unknown."""
    out = []
    for x in data.read_json(IDEAS, []):
        try:
            out.append({**x, "rules": rules.validate(x["rules"], allow_recipe=x["kind"] == "mix")})
        except (rules.BadRules, KeyError, TypeError):
            print(f"Skipped a damaged idea in {IDEAS}")
    return out


def save(items):
    data.write_json(IDEAS, items)


def as_recipe(x):
    return {"fn": rules.orders, "grid": rules.variants(x["rules"]), "name": x["name"], "source": x["source"], "url": x.get("url"),
            "about": rules.describe(x["rules"]), "kind": x["kind"], "missing": x.get("missing") or []}


def everything():
    built = {k: {**v, "kind": "built_in", "about": (v["fn"].__doc__ or "").strip().split("\n")[0], "missing": []} for k, v in RECIPES.items()}
    built["candle_range"]["about"] = "The next 4h candle sweeps one side of the range, closes back inside, trade to the other side."
    return {**built, **{x["id"]: as_recipe(x) for x in ideas()}}
