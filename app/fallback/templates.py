def sentences(f):
    m = f["metrics"]
    late = next((a for a in f["alerts"] if a["type"] == "late_start"), None)
    vs = lambda n: f' (usual {m[n]["usual"]})' if m[n]["usual"] else ""
    due = f["due"][0]["task"] if f["due"] else None
    return {
        "summary": f'Productivity was {m["productivity"]["today"]}{vs("productivity")}, focus {m["focus"]["today"]}{vs("focus")} and idle time {m["idle"]["today"]}{vs("idle")}.',
        "metrics_note": "", "rank_note": "",
        "day_note": f'Work ran from {f["arrival"]} to {f["leaving"]}.',
        "apps_note": f'AI tools: {f["ai_time"]}.',
        "idle_note": f'Idle time: {m["idle"]["today"]}{vs("idle")}.',
        "hours_note": "", "alerts_note": "" if f["alerts"] else "No alerts.",
        "tasks_note": f"Next in the list: {due}." if due else "No tasks due soon.",
        "break_tip": f'You are often less active around {f["break_tip_hour"]}. It may suit a break.' if f["break_tip_hour"] else "",
        "strengths": f'Active for {m["active"]["today"]}.',
        "improve": f'Started {late["value_min"]} min late.' if late else "Nothing flagged for timing.",
        "action": "Set a reminder 15 minutes before shift start." if late else "Keep the same routine.",
    }
