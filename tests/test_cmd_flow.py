"""Tests for cmd_flow / whales verb Option A cleanup."""

from __future__ import annotations

import sys

import pytest

from mdrap.cli import build_parser, main
from mdrap.cli.market import cmd_flow


def test_flow_default_prints_order_flow_tables(capsys) -> None:
    args = build_parser().parse_args(["flow", "MSFT", "-c", "100"])
    rc = cmd_flow(args)
    captured = capsys.readouterr()
    assert rc == 0
    assert "Order Flow Aggression Profile" in captured.out
    assert "MSFT" in captured.out
    assert "Institutional Broker & Market Participant Attribution" in captured.out
    assert captured.err == ""


def test_whales_verb_prints_same_as_flow(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["mdrap", "flow", "MSFT", "-c", "100"])
    with pytest.raises(SystemExit) as flow_exit:
        main()
    assert flow_exit.value.code == 0
    flow_out = capsys.readouterr()

    monkeypatch.setattr(sys, "argv", ["mdrap", "whales", "MSFT", "-c", "100"])
    with pytest.raises(SystemExit) as whales_exit:
        main()
    assert whales_exit.value.code == 0
    whales_out = capsys.readouterr()

    assert whales_out.out == flow_out.out
    assert whales_out.err == ""
    assert flow_out.err == ""


@pytest.mark.parametrize(
    ("argv", "expected_flag"),
    [
        (["flow", "AAPL", "--whales"], "--whales"),
        (["flow", "AAPL", "--export"], "--export"),
        (["flow", "AAPL", "--open"], "--open"),
    ],
)
def test_flow_deprecated_flags_warn_on_stderr_and_have_no_effect(
    argv: list[str], expected_flag: str, capsys, tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    args = build_parser().parse_args(argv)
    rc = cmd_flow(args)
    captured = capsys.readouterr()
    assert rc == 0
    assert "no longer implemented, had no effect" in captured.err
    assert expected_flag in captured.err
    assert "Order Flow Aggression Profile" in captured.out
    assert list(tmp_path.rglob("*.csv")) == []


def test_flow_export_path_does_not_create_file(capsys, tmp_path) -> None:
    out_file = tmp_path / "OrderFlow_AAPL.csv"
    args = build_parser().parse_args(["flow", "AAPL", "--export", str(out_file)])
    rc = cmd_flow(args)
    captured = capsys.readouterr()
    assert rc == 0
    assert "no longer implemented, had no effect" in captured.err
    assert "--export" in captured.err
    assert not out_file.exists()
