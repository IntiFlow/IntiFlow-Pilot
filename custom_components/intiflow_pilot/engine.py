"""Pure deterministic decision engine for IntiFlow Pilot."""

from __future__ import annotations

from datetime import datetime

from .models import (
    DecisionReason,
    EngineOutput,
    GridTelemetry,
    LoadConfig,
    LoadObservation,
    LoadRuntimeState,
    SlotAction,
    TariffStatus,
)


class IntiFlowEngine:
    """Arbitrates multi-load switching with EMA smoothing, tariff awareness, hysteresis, and priorities."""

    def __init__(self, smoothing_window_s: int = 30) -> None:
        self._smoothing_window_s = max(0, int(smoothing_window_s))
        self._smoothed_grid_w: float | None = None
        self._last_eval_at: datetime | None = None

    @property
    def smoothed_grid_w(self) -> float:
        """Return latest filtered grid power (W)."""
        return self._smoothed_grid_w or 0.0

    def reset_filter(self) -> None:
        """Reset EMA state."""
        self._smoothed_grid_w = None
        self._last_eval_at = None

    def _update_ema(self, now: datetime, raw_grid_w: float) -> float:
        """Apply time-aware exponential moving average on grid power."""
        if (
            self._smoothed_grid_w is None
            or self._last_eval_at is None
            or self._smoothing_window_s <= 0
        ):
            self._smoothed_grid_w = raw_grid_w
            self._last_eval_at = now
            return raw_grid_w

        dt = max(0.0, (now - self._last_eval_at).total_seconds())
        self._last_eval_at = now
        if dt == 0.0:
            return self._smoothed_grid_w

        alpha = dt / (self._smoothing_window_s + dt)
        self._smoothed_grid_w = (
            alpha * raw_grid_w + (1.0 - alpha) * self._smoothed_grid_w
        )
        return self._smoothed_grid_w

    @staticmethod
    def _effective_load_power(load: LoadConfig, obs: LoadObservation) -> float:
        """Return measured consumption if valid, otherwise configured nominal power."""
        if obs.measured_power_w is not None and obs.measured_power_w > 10.0:
            return obs.measured_power_w
        return load.hysteresis.p_nominal_w

    @staticmethod
    def _current_slot_action(load: LoadConfig, now: datetime) -> SlotAction:
        """Resolve active 15-minute slot action for current local timestamp."""
        day_idx = now.weekday()
        slot_idx = (now.hour * 60 + now.minute) // 15
        day_slots = load.weekly_schedule.get(day_idx)
        if not day_slots or slot_idx >= len(day_slots):
            return SlotAction.AUTO_SURPLUS
        return day_slots[slot_idx]

    @staticmethod
    def _elapsed_s(since: datetime | None, now: datetime) -> float:
        if since is None:
            return float("inf")
        return max(0.0, (now - since).total_seconds())

    def evaluate(
        self,
        telemetry: GridTelemetry,
        loads: list[LoadConfig],
        observations: dict[str, LoadObservation],
        states: dict[str, LoadRuntimeState],
    ) -> EngineOutput:
        """Evaluate all loads and return target switch states and telemetry metrics."""
        now = telemetry.now
        smoothed_grid = self._update_ema(now, telemetry.grid_power_w)
        net_export_w = max(0.0, -smoothed_grid)

        targets: dict[str, bool] = {}
        surplus_candidates: list[LoadConfig] = []

        for load in loads:
            state = states.setdefault(load.load_id, LoadRuntimeState())
            obs = observations.get(load.load_id, LoadObservation(actuator_is_on=False))
            if state.last_state_change_at is None:
                state.is_on = obs.actuator_is_on
                state.last_state_change_at = now

        is_tempo_red = telemetry.tariff_status == TariffStatus.TEMPO_RED
        is_off_peak_hc = telemetry.tariff_status in (
            TariffStatus.OFF_PEAK,
            TariffStatus.TEMPO_BLUE,
        )

        # Pass 1: Safety, Manual overrides, Tariff rules, and 15-minute Schedule resolution
        for load in loads:
            state = states[load.load_id]
            obs = observations.get(load.load_id, LoadObservation(actuator_is_on=False))
            slot_action = self._current_slot_action(load, now)
            state.current_slot_action = slot_action

            if not telemetry.grid_available or not obs.actuator_available or obs.safety_tripped:
                self._apply_transition(state, False, now, DecisionReason.SAFETY_OR_UNAVAILABLE, 0.0)
                targets[load.load_id] = False
                continue

            if (
                state.manual_mode != "none"
                and state.manual_expires_at is not None
                and now >= state.manual_expires_at
            ):
                state.manual_mode = "none"
                state.manual_expires_at = None

            if state.manual_mode == "on":
                power = self._effective_load_power(load, obs)
                self._apply_transition(state, True, now, DecisionReason.MANUAL_OVERRIDE, power)
                targets[load.load_id] = True
                continue

            if state.manual_mode == "off":
                self._apply_transition(state, False, now, DecisionReason.MANUAL_OVERRIDE, 0.0)
                targets[load.load_id] = False
                continue

            if slot_action == SlotAction.FORCE_ON:
                power = self._effective_load_power(load, obs)
                self._apply_transition(state, True, now, DecisionReason.SCHEDULE_FORCE_ON, power)
                targets[load.load_id] = True
                continue

            if slot_action == SlotAction.BLOCKED:
                self._apply_transition(state, False, now, DecisionReason.SCHEDULE_BLOCKED, 0.0)
                targets[load.load_id] = False
                continue

            if is_tempo_red and telemetry.tariff_block_surplus_on_red:
                self._apply_transition(state, False, now, DecisionReason.TARIFF_RED_BLOCKED, 0.0)
                targets[load.load_id] = False
                continue

            if is_off_peak_hc and telemetry.tariff_force_on_hc:
                power = self._effective_load_power(load, obs)
                self._apply_transition(state, True, now, DecisionReason.TARIFF_HC_FORCE_ON, power)
                targets[load.load_id] = True
                continue

            surplus_candidates.append(load)

        # Compute virtual surplus: net export + consumption of currently active AUTO_SURPLUS loads
        reclaimed_w = 0.0
        for load in surplus_candidates:
            state = states[load.load_id]
            obs = observations.get(load.load_id, LoadObservation(actuator_is_on=False))
            if state.is_on and obs.actuator_is_on:
                reclaimed_w += self._effective_load_power(load, obs)

        virtual_balance_w = -smoothed_grid + reclaimed_w
        virtual_surplus_w = max(0.0, virtual_balance_w)
        remaining_balance_w = virtual_balance_w

        battery_share_pool_w = 0.0
        if (
            telemetry.battery_power_w is not None
            and telemetry.battery_power_w > 0
            and telemetry.battery_soc_pct is not None
        ):
            battery_share_pool_w = telemetry.battery_power_w

        sorted_candidates = sorted(
            surplus_candidates, key=lambda item: (item.priority, item.name.lower())
        )

        active_loads = [l for l in sorted_candidates if states[l.load_id].is_on]
        inactive_loads = [l for l in sorted_candidates if not states[l.load_id].is_on]

        for load in active_loads:
            state = states[load.load_id]
            obs = observations.get(load.load_id, LoadObservation(actuator_is_on=False))
            hyst = load.hysteresis
            load_power = self._effective_load_power(load, obs)

            available_for_load = remaining_balance_w
            if (
                load.allow_battery_discharge_share
                and telemetry.battery_soc_pct is not None
                and telemetry.battery_soc_pct >= load.battery_min_soc_pct
            ):
                available_for_load += battery_share_pool_w

            post_load_balance = available_for_load - load_power
            on_duration = self._elapsed_s(state.last_state_change_at, now)

            if on_duration < hyst.t_min_on_s:
                state.confirm_off_since = None
                state.last_reason = DecisionReason.SURPLUS_MIN_ON_HOLD
                state.allocated_power_w = load_power
                remaining_balance_w -= load_power
                targets[load.load_id] = True
                continue

            if post_load_balance >= hyst.p_stop_w:
                state.confirm_off_since = None
                state.last_reason = DecisionReason.SURPLUS_ALLOCATED
                state.allocated_power_w = load_power
                remaining_balance_w -= load_power
                targets[load.load_id] = True
                continue

            if state.confirm_off_since is None:
                state.confirm_off_since = now

            if self._elapsed_s(state.confirm_off_since, now) < hyst.t_confirm_off_s:
                state.last_reason = DecisionReason.SURPLUS_CONFIRM_OFF_WAIT
                state.allocated_power_w = load_power
                remaining_balance_w -= load_power
                targets[load.load_id] = True
            else:
                self._apply_transition(
                    state, False, now, DecisionReason.SURPLUS_INSUFFICIENT, 0.0
                )
                targets[load.load_id] = False

        higher_priority_waiting = False
        for load in inactive_loads:
            state = states[load.load_id]
            hyst = load.hysteresis
            off_duration = self._elapsed_s(state.last_state_change_at, now)

            if off_duration < hyst.t_min_off_s:
                state.confirm_on_since = None
                state.last_reason = DecisionReason.SURPLUS_MIN_OFF_HOLD
                state.allocated_power_w = 0.0
                targets[load.load_id] = False
                continue

            if higher_priority_waiting and not load.allow_lower_priority_bypass:
                state.confirm_on_since = None
                state.last_reason = DecisionReason.SURPLUS_INSUFFICIENT
                state.allocated_power_w = 0.0
                targets[load.load_id] = False
                continue

            available_for_load = remaining_balance_w
            if (
                load.allow_battery_discharge_share
                and telemetry.battery_soc_pct is not None
                and telemetry.battery_soc_pct >= load.battery_min_soc_pct
            ):
                available_for_load += battery_share_pool_w

            if available_for_load >= hyst.p_start_w:
                if state.confirm_on_since is None:
                    state.confirm_on_since = now

                if self._elapsed_s(state.confirm_on_since, now) >= hyst.t_confirm_on_s:
                    self._apply_transition(
                        state, True, now, DecisionReason.SURPLUS_ALLOCATED, hyst.p_nominal_w
                    )
                    remaining_balance_w -= hyst.p_nominal_w
                    targets[load.load_id] = True
                else:
                    state.last_reason = DecisionReason.SURPLUS_CONFIRM_ON_WAIT
                    state.allocated_power_w = 0.0
                    higher_priority_waiting = True
                    targets[load.load_id] = False
            else:
                state.confirm_on_since = None
                state.last_reason = DecisionReason.SURPLUS_INSUFFICIENT
                state.allocated_power_w = 0.0
                higher_priority_waiting = True
                targets[load.load_id] = False

        return EngineOutput(
            smoothed_grid_power_w=round(smoothed_grid, 1),
            net_export_w=round(net_export_w, 1),
            reclaimed_load_power_w=round(reclaimed_w, 1),
            virtual_surplus_w=round(virtual_surplus_w, 1),
            remaining_surplus_w=round(max(0.0, remaining_balance_w), 1),
            tariff_status=telemetry.tariff_status.value,
            load_targets=targets,
        )

    @staticmethod
    def _apply_transition(
        state: LoadRuntimeState,
        target_on: bool,
        now: datetime,
        reason: DecisionReason,
        allocated_w: float,
    ) -> None:
        """Update state timestamps cleanly on state transition."""
        if state.is_on != target_on:
            state.is_on = target_on
            state.last_state_change_at = now
        state.confirm_on_since = None
        state.confirm_off_since = None
        state.last_reason = reason
        state.allocated_power_w = allocated_w
