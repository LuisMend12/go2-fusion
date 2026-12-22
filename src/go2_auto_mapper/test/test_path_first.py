from go2_auto_mapper.path_first import PathFirst

GOAL = (1.0, 2.0, 3.0, 40, 'frontier')


def asked(now=0.0, **kwargs):
    checker = PathFirst(True, **kwargs)
    return checker, checker.ask(GOAL, now)


def test_nothing_to_act_on_before_asking():
    assert PathFirst(True).verdict(0.0) is None


def test_waits_for_the_answer_and_keeps_the_question():
    checker, _ = asked()
    assert checker.verdict(1.0).action == 'wait'
    assert checker.pending is not None
    assert not checker.answered()


def test_a_path_sends_the_chosen_goal():
    checker, check = asked()
    check['result'] = True
    assert checker.answered()
    verdict = checker.verdict(0.3)
    assert (verdict.action, verdict.selected, verdict.escape) == ('send', GOAL, False)
    assert checker.pending is None


def test_no_path_skips_the_goal():
    checker, check = asked()
    check['result'] = False
    verdict = checker.verdict(0.3)
    assert (verdict.action, verdict.selected, verdict.escape) == ('skip', GOAL, False)
    assert checker.misses == 1


def test_three_misses_in_a_row_ask_for_open_space_then_start_over():
    checker = PathFirst(True, misses_to_escape=3)
    escapes = []
    for i in range(4):
        checker.ask(GOAL, float(i))['result'] = False
        escapes.append(checker.verdict(float(i)).escape)
    assert escapes == [False, False, True, False]


def test_a_path_ends_the_run_of_misses():
    checker = PathFirst(True, misses_to_escape=3)
    for result in (False, False, True, False, False):
        checker.ask(GOAL, 0.0)['result'] = result
        verdict = checker.verdict(0.0)
    assert not verdict.escape
    assert checker.misses == 2


def test_a_planner_that_never_answers_does_not_stop_exploring():
    checker, _ = asked(timeout_s=5.0)
    assert checker.verdict(4.9).action == 'wait'
    verdict = checker.verdict(5.1)
    assert (verdict.action, verdict.selected) == ('send', GOAL)


def test_an_old_answer_is_dropped_so_the_goal_is_chosen_again():
    checker, check = asked(stale_s=10.0)
    check['result'] = True
    assert checker.verdict(10.5) is None
    assert checker.pending is None


def test_off_by_default_and_forget_drops_the_question():
    assert not PathFirst(False).enabled
    checker, _ = asked()
    checker.forget()
    assert checker.verdict(0.1) is None
