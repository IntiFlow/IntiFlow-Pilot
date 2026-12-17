"""Unit tests for IntiFlowEngine."""

from datetime import datetime, timedelta
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from custom_components.intiflow_pilot.engine import IntiFlowEngine
from custom_components.intiflow_pilot.models import (
    DecisionReason,
    GridTelemetry,
    HysteresisConfig,
    LoadConfig,
    LoadObservation,
    LoadRuntimeState,
    SlotAction,
    TariffStatus,
)


def _make_load(load_id: str = "l1", name: str = "Cumulus", p_start: float = 1000.0, priority: int = 1) -> LoadConfig:
    return LoadConfig(
        load_id=load_id,
        name=name,
        actuator_entity_ids=[f"switch.{load_id}"],
        priority=priority,
        hysteresis=HysteresisConfig(
            p_start_w=p_start,
            p_stop_w=-200.0,
            p_nominal_w=p_start,
            t_confirm_on_s=30,
            t_confirm_off_s=30,
            t_min_on_s=60,
            t_min_off_s=60,
        ),
    )


def test_surplus_confirm_and_allocate():
    engine = IntiFlowEngine(smoothing_window_s=0)
    load = _make_load(p_start=1000.0)
    states = {"l1": LoadRuntimeState(is_on=False, last_state_change_at=datetime(2026, 1, 1, 10, 0, 0))}
    obs = {"l1": LoadObservation(actuator_is_on=False, actuator_available=True)}

    t1 = datetime(2026, 1, 1, 10, 5, 0)
    out1 = engine.evaluate(GridTelemetry(now=t1, grid_power_w=-1500.0), [load], obs, states)
    assert out1.load_targets["l1"] is False
    assert states["l1"].last_reason == DecisionReason.SURPLUS_CONFIRM_ON_WAIT

    t2 = t1 + timedelta(seconds=35)
    out2 = engine.evaluate(GridTelemetry(now=t2, grid_power_w=-1500.0), [load], obs, states)
    assert out2.load_targets["l1"] is True
    assert states["l1"].last_reason == DecisionReason.SURPLUS_ALLOCATED


def test_tempo_red_blocks_surplus():
    engine = IntiFlowEngine(smoothing_window_s=0)
    load = _make_load()
    states = {"l1": LoadRuntimeState(is_on=False, last_state_change_at=datetime(2026, 1, 1, 10, 0, 0))}
    obs = {"l1": LoadObservation(actuator_is_on=False, actuator_available=True)}

    t1 = datetime(2026, 1, 1, 10, 5, 0)
    out = engine.evaluate(
        GridTelemetry(
            now=t1,
            grid_power_w=-2500.0,
            tariff_status=TariffStatus.TEMPO_RED,
            tariff_block_surplus_on_red=True,
        ),
        [load],
        obs,
        states,
    )
    assert out.load_targets["l1"] is False
    assert states["l1"].last_reason == DecisionReason.TARIFF_RED_BLOCKED


def test_schedule_blocked():
    engine = IntiFlowEngine(smoothing_window_s=0)
    load = _make_load()
    t1 = datetime(2026, 1, 1, 10, 5, 0)
    slot_idx = (t1.hour * 60 + t1.minute) // 15
    load.weekly_schedule[t1.weekday()][slot_idx] = SlotAction.BLOCKED

    states = {"l1": LoadRuntimeState(is_on=False, last_state_change_at=datetime(2026, 1, 1, 9, 0, 0))}
    obs = {"l1": LoadObservation(actuator_is_on=False, actuator_available=True)}

    out = engine.evaluate(GridTelemetry(now=t1, grid_power_w=-2500.0), [load], obs, states)
    assert out.load_targets["l1"] is False
    assert states["l1"].last_reason == DecisionReason.SCHEDULE_BLOCKED
