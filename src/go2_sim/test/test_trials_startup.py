"""A run whose simulator, SLAM or Nav2 never comes up is retried, not scored as stuck."""

import os

from go2_sim import trials


def runner(*reasons):
    """Make a fake run_one that ends with each reason in turn."""
    calls = []

    def run():
        calls.append(len(calls))
        return {'end_reason': reasons[len(calls) - 1]}
    return run, calls


def test_startup_names_the_first_missing_part():
    assert trials.startup_missing(False, False) == 'no lidar on /point_cloud2'
    assert trials.startup_missing(True, False) == 'no map from SLAM'
    assert trials.startup_missing(True, True) == 'Nav2 not ready'


def test_a_run_that_starts_is_not_retried():
    run, calls = runner('timeout')
    result = trials.run_with_retries(run, 1, lambda _a: None, lambda _t: None)
    assert result['end_reason'] == 'timeout' and len(calls) == 1


def test_a_stuck_run_is_not_retried():
    run, calls = runner('stuck: moved < 0.25 m in 180 s')
    trials.run_with_retries(run, 1, lambda _a: None, lambda _t: None)
    assert len(calls) == 1


def test_a_failed_start_is_retried_once_and_its_logs_kept():
    run, calls = runner('startup timeout: no map from SLAM', 'timeout')
    kept, said = [], []
    result = trials.run_with_retries(run, 1, kept.append, said.append)
    assert result['end_reason'] == 'timeout'
    assert len(calls) == 2 and kept == [1]
    assert 'no map from SLAM' in said[0] and 'attempt 2 of 2' in said[0]


def test_retries_stop_at_the_limit():
    run, calls = runner(*['startup timeout: no map from SLAM'] * 5)
    result = trials.run_with_retries(run, 2, lambda _a: None, lambda _t: None)
    assert len(calls) == 3 and trials.is_startup_failure(result)


def test_zero_retries_runs_once():
    run, calls = runner('startup timeout: no map from SLAM', 'timeout')
    trials.run_with_retries(run, 0, lambda _a: None, lambda _t: None)
    assert len(calls) == 1


def test_failed_logs_are_renamed_and_other_runs_left_alone(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    for name in ('run_03_launch.log', 'run_03_explorer.log', 'run_13_launch.log'):
        (logs / name).write_text('x')
    trials.keep_failed_logs(str(tmp_path), 2, 1)
    assert sorted(os.listdir(logs)) == [
        'run_03_attempt1_explorer.log', 'run_03_attempt1_launch.log', 'run_13_launch.log']
    (logs / 'run_03_launch.log').write_text('second try')
    trials.keep_failed_logs(str(tmp_path), 2, 2)
    assert 'run_03_attempt2_launch.log' in os.listdir(logs)
    assert 'run_03_attempt1_launch.log' in os.listdir(logs)
