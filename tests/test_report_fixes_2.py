from app.facts.builder import breaks_taken
from app.metrics import breaks as br
from app.validate.schema import false_claim, field_claim

FACTS = dict(day_result=dict(measures=[dict(name="Attendance", result="goal met"),
                                       dict(name="Idle Time", result="goal met"),
                                       dict(name="Idle Outside Breaks", result="goal missed: 1h 30m over")]))

def test_met_goal_is_not_something_to_improve():
    assert field_claim("improve", "Attendance was 106.2%, lower than before.", FACTS)
    assert not field_claim("improve", "Idle time outside of breaks was 2h 0m.", FACTS)

def test_break_is_only_its_counted_time():
    block = dict(kind="tea", start="18:00", end="20:00", break_min=15, idle_min=105)
    taken = breaks_taken(dict(idle=dict(blocks=[block])))
    assert taken[0]["break_to"] == "18:15" and taken[0]["idle_until"] == "20:00"
    f = dict(breaks_taken=taken)
    assert false_claim("They took a tea break from 18:00 to 20:00.", f)
    assert not false_claim("They took a tea break from 18:00 to 18:15.", f)
    assert false_claim("There was 1h 45m of idle time during a tea break.", f)

def test_total_idle_uses_its_own_average():
    f = dict(idle=dict(total_history=dict(today_is="1h 43m higher")))
    assert false_claim("Idle time was 3h 0m, which is 1h 30m higher than before.", f)
    assert not false_claim("Idle time was 3h 0m, which is 1h 43m higher than before.", f)

def test_rare_break_is_not_usual():
    slot = dict(kind="tea", time="x", minutes=15, dip=False, quiet_hour=18, quiet_pct=88, day_pct=87,
                lowest_days=0, usual_start="6:30 PM", break_days=3, call_days=0)
    facts = br.facts("A", dict(days=21, slots=[slot], logged=None))
    assert facts["tea"]["usual_break_start"] is None
    assert field_claim("tea_why", "This is your usual break time.", facts)
