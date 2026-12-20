import random
import unittest

from handoff_watchdog import Finding, TraceError, Watchdog, load_events, parse_event, scan


def hop(a, b, task="t", message=None):
    event = {"type": "handoff", "from": a, "to": b, "task": task}
    if message is not None:
        event["message"] = message
    return event


def kinds(findings):
    return [(f.kind, f.index) for f in findings]


class HandoffLoops(unittest.TestCase):
    def test_ping_pong_is_flagged_on_the_third_round_trip(self):
        events = [hop("a", "b"), hop("b", "a")] * 3
        found = scan(events)
        self.assertEqual(kinds(found), [("handoff_loop", 6)])
        self.assertEqual(set(found[0].agents), {"a", "b"})
        self.assertIn("a -> b -> a", found[0].detail)

    def test_two_round_trips_are_not_a_loop(self):
        self.assertEqual(scan([hop("a", "b"), hop("b", "a")] * 2), [])

    def test_repeats_setting_changes_the_threshold(self):
        events = [hop("a", "b"), hop("b", "a")] * 2
        self.assertEqual(kinds(scan(events, min_repeats=2)), [("handoff_loop", 4)])

    def test_three_agent_cycle(self):
        events = [hop("a", "b"), hop("b", "c"), hop("c", "a")] * 3
        found = scan(events)
        self.assertEqual(kinds(found), [("handoff_loop", 9)])
        self.assertEqual(set(found[0].agents), {"a", "b", "c"})

    def test_handoff_to_itself_repeated(self):
        found = scan([hop("a", "a")] * 3)
        self.assertEqual(kinds(found), [("handoff_loop", 3)])

    def test_a_loop_after_real_progress_is_still_found(self):
        events = [hop("p", "a"), hop("a", "b")] + [hop("b", "c"), hop("c", "b")] * 3
        self.assertEqual(kinds(scan(events)), [("handoff_loop", 8)])

    def test_cycle_longer_than_max_cycle_is_ignored(self):
        names = ["a", "b", "c", "d"]
        ring = [hop(names[i], names[(i + 1) % 4]) for i in range(4)]
        self.assertEqual(scan(ring * 3, max_cycle=3), [])
        self.assertEqual(kinds(scan(ring * 3, max_cycle=4)), [("handoff_loop", 12)])

    def test_a_loop_is_reported_once_while_it_continues(self):
        events = [hop("a", "b"), hop("b", "a")] * 6
        self.assertEqual(len(scan(events)), 1)

    def test_a_loop_is_reported_again_after_it_breaks(self):
        loop = [hop("a", "b"), hop("b", "a")] * 3
        events = loop + [hop("a", "z"), hop("z", "y")] + loop
        self.assertEqual(len(scan(events)), 2)

    def test_tasks_are_tracked_separately(self):
        events = []
        for _ in range(3):
            events += [hop("a", "b", "t1"), hop("a", "c", "t2"), hop("b", "a", "t1"), hop("c", "a", "t2")]
        found = scan(events)
        self.assertEqual({f.task for f in found}, {"t1", "t2"})
        self.assertEqual(len(found), 2)

    def test_interleaving_with_another_task_does_not_hide_a_loop(self):
        events = []
        for i in range(3):
            events += [hop("a", "b", "t1"), hop("x", f"y{i}", "t2"), hop("b", "a", "t1")]
        self.assertEqual([f.task for f in scan(events)], ["t1"])

    def test_events_without_a_task_share_one_history(self):
        events = [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}] * 3
        found = scan(events)
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].task)


class RepeatedMessages(unittest.TestCase):
    def test_same_message_three_times_is_flagged(self):
        events = [hop("a", "b", message="Fix and resubmit.")] * 3
        found = [f for f in scan(events) if f.kind == "repeated_message"]
        self.assertEqual(kinds(found), [("repeated_message", 3)])

    def test_spacing_and_case_do_not_hide_a_repeat(self):
        events = [
            hop("a", "b", message="Fix and resubmit."),
            hop("a", "b", message="fix  and   RESUBMIT."),
            hop("a", "b", message="Fix and resubmit.\n"),
        ]
        self.assertEqual(len([f for f in scan(events) if f.kind == "repeated_message"]), 1)

    def test_different_messages_are_fine(self):
        events = [hop("a", "b", message=f"attempt {i}") for i in range(6)]
        self.assertEqual([f for f in scan(events) if f.kind == "repeated_message"], [])

    def test_same_text_on_another_route_does_not_count(self):
        events = [hop("a", "b", message="ok"), hop("a", "c", message="ok"), hop("a", "d", message="ok")]
        self.assertEqual([f for f in scan(events) if f.kind == "repeated_message"], [])

    def test_reported_once_not_on_every_later_repeat(self):
        events = [hop("a", "b", message="again")] * 8
        self.assertEqual(len([f for f in scan(events) if f.kind == "repeated_message"]), 1)

    def test_setting_changes_the_threshold(self):
        events = [hop("a", "b", message="again")] * 2
        self.assertEqual(len(scan(events, same_message=2)), 1)

    def test_events_without_a_message_are_ignored(self):
        self.assertEqual([f for f in scan([hop("a", "b")] * 5) if f.kind == "repeated_message"], [])


class Deadlocks(unittest.TestCase):
    def wait(self, agent, on):
        return {"type": "wait", "agent": agent, "on": on}

    def test_two_agents_waiting_on_each_other(self):
        found = scan([self.wait("a", "b"), self.wait("b", "a")])
        self.assertEqual(kinds(found), [("deadlock", 2)])
        self.assertEqual(set(found[0].agents), {"a", "b"})
        self.assertIn("b -> a -> b", found[0].detail)

    def test_three_agent_ring(self):
        found = scan([self.wait("a", "b"), self.wait("b", "c"), self.wait("c", "a")])
        self.assertEqual(kinds(found), [("deadlock", 3)])
        self.assertEqual(set(found[0].agents), {"a", "b", "c"})

    def test_a_chain_is_not_a_deadlock(self):
        self.assertEqual(scan([self.wait("a", "b"), self.wait("b", "c"), self.wait("c", "d")]), [])

    def test_waiting_on_yourself(self):
        found = scan([self.wait("a", "a")])
        self.assertEqual(kinds(found), [("deadlock", 1)])
        self.assertEqual(found[0].agents, ("a",))

    def test_release_breaks_the_wait(self):
        events = [self.wait("a", "b"), {"type": "release", "agent": "a"}, self.wait("b", "a")]
        self.assertEqual(scan(events), [])

    def test_an_agent_outside_the_cycle_is_not_blamed(self):
        found = scan([self.wait("a", "b"), self.wait("b", "a"), self.wait("c", "a")])
        self.assertEqual(kinds(found), [("deadlock", 2)])

    def test_same_deadlock_is_reported_once(self):
        found = scan([self.wait("a", "b"), self.wait("b", "a"), self.wait("a", "b")])
        self.assertEqual(len(found), 1)

    def test_deadlock_can_happen_again_after_release(self):
        events = [
            self.wait("a", "b"), self.wait("b", "a"),
            {"type": "release", "agent": "a"}, {"type": "release", "agent": "b"},
            self.wait("a", "b"), self.wait("b", "a"),
        ]
        self.assertEqual(kinds(scan(events)), [("deadlock", 2), ("deadlock", 6)])

    def test_agent_waiting_on_two_others_one_of_which_closes_the_ring(self):
        events = [self.wait("a", "b"), self.wait("a", "c"), self.wait("c", "a")]
        self.assertEqual(kinds(scan(events)), [("deadlock", 3)])

    def test_random_waits_match_a_brute_force_check(self):
        rng = random.Random(7)
        names = list("abcde")
        for _ in range(300):
            dog = Watchdog()
            waits: dict[str, set[str]] = {}
            for _step in range(rng.randint(1, 14)):
                if rng.random() < 0.25:
                    agent = rng.choice(names)
                    waits.pop(agent, None)
                    self.assertEqual(dog.observe({"type": "release", "agent": agent}), [])
                    continue
                agent, on = rng.choice(names), rng.choice(names)
                had_cycle = _has_cycle(waits)
                waits.setdefault(agent, set()).add(on)
                found = dog.observe({"type": "wait", "agent": agent, "on": on})
                if found:
                    self.assertTrue(_has_cycle(waits), "reported a deadlock where none exists")
                if _has_cycle(waits) and not had_cycle:
                    self.assertTrue(found, "missed a deadlock the new wait created")


def _has_cycle(waits):
    state = {}

    def visit(node):
        state[node] = 1
        for nxt in waits.get(node, ()):
            if state.get(nxt) == 1:
                return True
            if nxt not in state and visit(nxt):
                return True
        state[node] = 2
        return False

    return any(node not in state and visit(node) for node in list(waits))


class Validation(unittest.TestCase):
    def test_unknown_type(self):
        with self.assertRaises(TraceError):
            parse_event({"type": "dance"})

    def test_handoff_needs_both_names(self):
        with self.assertRaises(TraceError):
            parse_event({"type": "handoff", "from": "a"})

    def test_empty_name_is_rejected(self):
        with self.assertRaises(TraceError):
            parse_event({"type": "wait", "agent": "  ", "on": "b"})

    def test_task_and_message_must_be_text(self):
        with self.assertRaises(TraceError):
            parse_event({"from": "a", "to": "b", "task": 5})
        with self.assertRaises(TraceError):
            parse_event({"from": "a", "to": "b", "message": ["x"]})

    def test_not_an_object(self):
        with self.assertRaises(TraceError):
            parse_event(["a", "b"])

    def test_bad_settings(self):
        for kwargs in ({"min_repeats": 1}, {"max_cycle": 0}, {"same_message": 1}, {"min_repeats": 2.5}, {"max_cycle": True}):
            with self.assertRaises(ValueError):
                Watchdog(**kwargs)

    def test_a_bad_event_does_not_count_as_seen(self):
        dog = Watchdog()
        with self.assertRaises(TraceError):
            dog.observe({"type": "nope"})
        self.assertEqual(dog.events_seen, 0)

    def test_finding_to_dict(self):
        f = Finding("deadlock", 2, ("a", "b"), "x", "t")
        self.assertEqual(f.to_dict()["event"], 2)
        self.assertEqual(f.to_dict()["agents"], ["a", "b"])


class Loading(unittest.TestCase):
    def test_json_lines_with_blank_lines(self):
        text = '{"from": "a", "to": "b"}\n\n{"type": "release", "agent": "a"}\n'
        self.assertEqual(len(load_events(text)), 2)

    def test_json_array(self):
        self.assertEqual(len(load_events('[{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]')), 2)

    def test_bad_line_is_named(self):
        with self.assertRaises(TraceError) as ctx:
            load_events('{"from": "a", "to": "b"}\n{oops}\n')
        self.assertIn("line 2", str(ctx.exception))

    def test_bad_event_is_named(self):
        with self.assertRaises(TraceError) as ctx:
            load_events('{"from": "a", "to": "b"}\n{"type": "wait", "agent": "a"}\n')
        self.assertIn("line 2", str(ctx.exception))

    def test_empty_trace(self):
        for text in ("", "  \n", "[]"):
            with self.assertRaises(TraceError):
                load_events(text)

    def test_broken_array(self):
        with self.assertRaises(TraceError):
            load_events('[{"from": "a"')


class Random(unittest.TestCase):
    def test_random_traces_never_crash_and_findings_point_at_real_events(self):
        rng = random.Random(11)
        names = list("abcd")
        for _ in range(400):
            events = []
            for _step in range(rng.randint(1, 40)):
                roll = rng.random()
                task = rng.choice(["t1", "t2", None])
                if roll < 0.6:
                    events.append({"type": "handoff", "from": rng.choice(names), "to": rng.choice(names),
                                   "task": task, "message": rng.choice(["x", "y", None])})
                elif roll < 0.85:
                    events.append({"type": "wait", "agent": rng.choice(names), "on": rng.choice(names)})
                else:
                    events.append({"type": "release", "agent": rng.choice(names)})
            for f in scan(events):
                self.assertTrue(1 <= f.index <= len(events))
                self.assertTrue(f.agents)


if __name__ == "__main__":
    unittest.main()
