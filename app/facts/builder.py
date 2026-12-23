"""Small, pre-formatted facts for the model, so it copies and never calculates."""
def hm(m):
    if m is None: return None
    h, m = divmod(abs(int(m)), 60)
    return f"{h}h {m}m" if h else f"{m}m"

def build_facts(r):
    k = r["key_metrics"]
    fmt = {"active": hm, "idle": hm, "late": lambda v: None if v is None else f"{v} min"}
    metrics = {n: {"today": fmt.get(n, lambda v: f"{v}%")(k[n]["today"]),
                   "usual": None if k[n]["avg_7"] is None else fmt.get(n, lambda v: f"{v}%")(k[n]["avg_7"])}
               for n in ("active", "attendance", "idle", "productivity", "focus", "late")}
    return {
        "name": r["employee"], "date": str(r["date"]), "arrival": k["arrival"], "leaving": k["leaving"],
        "expected": hm(k["expected_min"]), "metrics": metrics,
        "tasks": [{"task": t["task"], "priority": t["priority"], "time": hm(t["min"])} for t in r["your_day"]["tasks"][:5]],
        "apps": [{"app": a["app"], "time": hm(a["min"])} for a in r["top_activities"]["apps"][:6]],
        "ai_time": hm(r["ai_usage"]["total_min"]),
        "idle_blocks": [{"from": b["start"], "to": b["end"], "time": hm(b["min"])} for b in r["idle"]["top_3"]],
        "hours": [{"hour": f'{h["hour"]}:00', "active": f'{h["pct"]}%', "level": h["level"]} for h in r["hours"]],
        "due": [{"task": t["task"], "priority": t["priority"], "due": str(t["due"] or "no date")} for t in r["tasks_due"][:5]],
        "alerts": r["alerts"],
        "break_tip_hour": None if r["break_tip_hour"] is None else f'{r["break_tip_hour"]}:00',
    }
