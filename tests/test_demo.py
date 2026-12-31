from pathlib import Path

import main

SAMPLE = Path(__file__).parent.parent / "data" / "sample_game_log.json"


def test_demo_mode_runs_without_keys(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(main, "ROOT", tmp_path)
    main.main(["--log", str(SAMPLE), "--delay", "0"])
    output = capsys.readouterr().out
    assert "25 events commented" in output
    assert "excitement" not in output.lower()
    assert len(list((tmp_path / "logs").glob("session_*.json"))) == 1
