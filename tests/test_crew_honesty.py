"""A crew task with no runner did nothing, and its report says so (ADR-0039)."""

from bigbang.crew import build_default_crew


def test_a_preset_crew_without_runners_reports_its_stages_as_simulated():
    crew = build_default_crew(goal="verify bigBangEnv", preset="engineering", process="hierarchical")
    report = crew.kickoff(goal="verify bigBangEnv")
    runner_tasks = {t.task_id for t in crew.tasks if t.runner is not None}
    assert set(report["stages_real"]) <= runner_tasks | ({"crew_manager_signoff"} if runner_tasks else set())
    for node in report["graph"]["nodes"]:
        if node["node_id"] not in runner_tasks:
            assert node["node_id"] in report["stages_simulated"]
            assert node["output"]["summary"].startswith("Simulated")
