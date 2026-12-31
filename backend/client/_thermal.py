"""The steady-state thermal estimate of a solved motor, for scripts and ``coilem thermal``.

    result = coilem.solve(motor, analyses=["torque", "back_emf", "losses"])
    estimate = coilem.thermal(result)
    print(estimate.hottest_part, estimate.hottest_C, estimate.winding_margin_K)

The estimate starts from the losses of a solved run, so the run must include
the ``losses`` analysis. Its cooling values are assumptions about the
installation: without any, the app's still-air starter values are used and
recorded with the result. The estimate is experimental; see MATERIALS.md.
"""

from __future__ import annotations

import copy
import csv
import difflib
import json
import math
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from backend.client._errors import InputError
from backend.client._results import Result

if TYPE_CHECKING:
    from backend.models import LossTable, MotorConfig
    from backend.models.thermal import ThermalInputs

THERMAL_FILE_SCHEMA = "coilem.client_thermal/v1"
THERMAL_CURVE_FILE_SCHEMA = "coilem.client_thermal_curve/v1"
THERMAL_EFFICIENCY_FILE_SCHEMA = "coilem.client_thermal_efficiency/v1"
# Documents `coilem thermal` and `coilem thermal-curve` write; both carry their inputs under "thermal_inputs".
CLI_THERMAL_SCHEMA = "coilem.cli.thermal/v1"
CLI_THERMAL_CURVE_SCHEMA = "coilem.cli.thermal_curve/v1"
CLI_THERMAL_EFFICIENCY_SCHEMA = "coilem.cli.thermal_efficiency/v1"
THERMAL_DOCUMENT_SCHEMAS: tuple[str, ...] = (THERMAL_FILE_SCHEMA, THERMAL_CURVE_FILE_SCHEMA, THERMAL_EFFICIENCY_FILE_SCHEMA,
                                             CLI_THERMAL_SCHEMA, CLI_THERMAL_CURVE_SCHEMA, CLI_THERMAL_EFFICIENCY_SCHEMA)
COOLING_MODES: tuple[str, ...] = ("still_air", "forced_air", "liquid_jacket")
INSULATION_CLASSES: tuple[str, ...] = ("A", "B", "F", "H")
# The three values that say how fast heat leaves. They belong to a kind of cooling.
COEFFICIENTS: tuple[str, ...] = ("housing_h_W_m2K", "end_space_h_W_m2K", "airgap_h_W_m2K")
# The app's starter values (THERMAL_STARTER in frontend/src/public/thermal.ts): illustrative, not measured.
STILL_AIR_STARTER: dict[str, Any] = {
    "cooling": "still_air",
    "ambient_C": 25.0,
    "insulation_class": "F",
    "housing_h_W_m2K": 10.0,
    "end_space_h_W_m2K": 10.0,
    "airgap_h_W_m2K": 20.0,
    "housing_thickness_mm": 3.0,
    "slot_liner_mm": 0.1,
    "contact_m2K_W": 0.001,
    "bearing_to_housing_K_W": 2.0,
    "rotor_to_bearing_K_W": 3.0,
    "hotspot_allowance_K": 15.0,
    # Outer-rotor motors only: hub, mount and airframe together.
    "mount_to_ambient_K_W": 10.0,
    "coefficient_source": "coilEM still-air starter v1: illustrative cooling, construction and hotspot assumptions; uncalibrated, not measured.",
}
# Conductor-grade aluminium is about 235 W/(m K). The model's own default is copper's, and it refuses
# an aluminium winding that names no conductivity, so an aluminium design starts from this value.
ALUMINIUM_CONDUCTOR_K_W_MK = 235.0
# Parts in the order a person reads them: hottest-running first, the air last.
PART_ORDER: tuple[str, ...] = ("end_winding", "winding", "teeth", "yoke", "housing", "mount", "magnets", "rotor", "bearings", "airgap", "end_air")
PART_NAMES: dict[str, str] = {
    "end_winding": "end winding", "winding": "slot winding", "teeth": "stator teeth", "yoke": "stator yoke", "housing": "housing",
    "mount": "stator mount", "magnets": "magnets", "rotor": "rotor", "bearings": "bearings", "airgap": "air gap", "end_air": "end-space air",
}


def thermal_inputs(
    *,
    outer_rotor: bool = False,
    aluminium: bool = False,
    cooling: str | None = None,
    ambient_C: float | None = None,  # noqa: N803 - the unit is part of the name
    insulation_class: str | None = None,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The complete thermal inputs for an estimate, as the request names them.

    The still-air starter values are the starting point and ``inputs`` (any
    thermal input by its name, see ``coilem schema``) is applied over them.
    Choosing another ``cooling`` drops the starter's three heat-transfer values
    and their source: another kind of cooling cannot inherit still-air numbers,
    so they must then be given in ``inputs``.

    An ``aluminium`` winding starts from aluminium's conductor conductivity
    (``ALUMINIUM_CONDUCTOR_K_W_MK``) where ``inputs`` gives none.

    Raises:
        InputError: A value is missing, unknown or out of range; ``.field`` is
            ``thermal.<name>``.
    """

    return _input_model(outer_rotor=outer_rotor, aluminium=aluminium, cooling=cooling, ambient_C=ambient_C,
                        insulation_class=insulation_class, inputs=inputs).model_dump(mode="json")


def _input_model(*, outer_rotor: bool, aluminium: bool, cooling: str | None, ambient_C: float | None,  # noqa: N803
                 insulation_class: str | None, inputs: Mapping[str, Any] | None) -> Any:
    """The validated inputs, with only the starter and given values marked as set.

    The estimate reads which inputs were set (an aluminium winding must name its
    conductor conductivity), so the model is built once and never from its own dump.
    """

    from pydantic import ValidationError

    from backend.models.thermal import ThermalInputs

    if not isinstance(inputs, Mapping) and inputs is not None:
        raise InputError("thermal inputs must be a mapping of input names to values", field="thermal")
    given = dict(inputs or {})
    if given.get("schema") in THERMAL_DOCUMENT_SCHEMAS:
        # A document saved by ThermalEstimate.save, ThermalCurve.save or the command line: its inputs are used.
        saved = given.get("thermal_inputs", given.get("inputs"))
        if not isinstance(saved, Mapping):
            raise InputError("thermal: the saved document has no thermal inputs", field="thermal")
        given = dict(saved)
    for name in given:
        if name not in ThermalInputs.model_fields:
            close = difflib.get_close_matches(str(name), list(ThermalInputs.model_fields), n=1)
            raise InputError(
                f"thermal.{name}: there is no thermal input with that name", field=f"thermal.{name}",
                suggestion=(f"Did you mean thermal.{close[0]}? " if close else "")
                + "`coilem schema` lists every thermal input with its unit.",
            )
    if not outer_rotor:
        # The mount belongs to an outer-rotor motor. An inner rotor does not use it, so it is not recorded
        # with the estimate; a starter set or an inputs file written for an outer rotor stays usable.
        given.pop("mount_to_ambient_K_W", None)
    if cooling is not None and "cooling" in given and given["cooling"] != cooling:
        for key in (*COEFFICIENTS, "coefficient_source"):
            given.pop(key, None)
    for name, value in (("cooling", cooling), ("ambient_C", ambient_C), ("insulation_class", insulation_class)):
        if value is not None:
            given[name] = value
    values = dict(STILL_AIR_STARTER)
    if not outer_rotor:
        values.pop("mount_to_ambient_K_W")
    if aluminium:
        values["conductor_k_W_mK"] = ALUMINIUM_CONDUCTOR_K_W_MK
    chosen = given.get("cooling", "still_air")
    if chosen not in COOLING_MODES:
        raise InputError(f"cooling must be one of {', '.join(COOLING_MODES)} (got {chosen!r})", field="thermal.cooling")
    if chosen != "still_air":
        for name in (*COEFFICIENTS, "coefficient_source"):
            values.pop(name)
        missing = [name for name in (*COEFFICIENTS, "coefficient_source") if given.get(name) in (None, "")]
        if missing:
            raise InputError(
                f"{chosen} cooling needs {', '.join(missing)}: the still-air starter values do not apply to it",
                field=f"thermal.{missing[0]}",
                suggestion="Give the three heat-transfer values for your installation and a coefficient_source saying where they come from.",
            )
    values.update(given)
    try:
        return ThermalInputs.model_validate(values)
    except ValidationError as exc:
        # The validator prefixes a model's own messages with "Value error, "; the message already says what is wrong.
        problems = [(f"thermal.{'.'.join(str(part) for part in error['loc'])}" if error["loc"] else "thermal",
                     str(error["msg"]).removeprefix("Value error, "))
                    for error in exc.errors()]
        field, message = problems[0]
        raise InputError(f"{field}: {message}", field=field, problems=problems) from None


def _read_document(path: str | Path, what: str) -> dict[str, Any]:
    try:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise InputError(f"{path}: cannot read the file ({exc.strerror or exc})", field="path", error_code="DESIGN_FILE_UNREADABLE") from None
    except ValueError as exc:
        raise InputError(f"{path}: not JSON ({exc})", field="path", error_code="DESIGN_FILE_UNREADABLE") from None
    if not isinstance(loaded, dict):
        raise InputError(f"{path}: not a saved {what}", field="path")
    return loaded


class ThermalEstimate:
    """A steady-state thermal estimate.

    ``data`` holds the whole estimate as the app returns it (JSON-compatible)
    and ``inputs`` the complete inputs it used, starter values included.
    ``status`` is ``"experimental"`` for an estimate with temperatures and
    ``"unavailable"`` when none could be given; ``status_reason`` says why.
    """

    __slots__ = ("data", "inputs")

    def __init__(self, data: Mapping[str, Any], inputs: Mapping[str, Any] | None = None) -> None:
        if not isinstance(data, Mapping) or data.get("kind") != "steady_state_thermal":
            raise ValueError("Not a coilEM thermal estimate")
        self.data: dict[str, Any] = dict(data)
        self.inputs: dict[str, Any] = dict(inputs if inputs is not None else data.get("inputs") or {})

    @property
    def status(self) -> str:
        return self.data["status"]

    @property
    def status_reason(self) -> str:
        return self.data["status_reason"]

    @property
    def available(self) -> bool:
        return self.status != "unavailable" and self.hottest_part is not None

    @property
    def parts(self) -> dict[str, dict[str, Any]]:
        """Every part with its temperature, limit, margin and heat, hottest-running parts first."""

        nodes = self.data.get("nodes") or {}
        return {name: nodes[name] for name in PART_ORDER if name in nodes}

    @property
    def temperatures_C(self) -> dict[str, float | None]:  # noqa: N802 - the unit is part of the name
        return {name: part.get("temperature_C") for name, part in self.parts.items()}

    @property
    def hottest_part(self) -> str | None:
        return self.data.get("hottest_node")

    @property
    def hottest_C(self) -> float | None:  # noqa: N802
        return self.temperatures_C.get(self.hottest_part) if self.hottest_part else None

    @property
    def winding_margin_K(self) -> float | None:  # noqa: N802
        """Room left under the winding's limit, for the winding part closest to it. Negative means over."""

        margins = [part["margin_K"] for name, part in self.parts.items() if name in ("winding", "end_winding") and part.get("margin_K") is not None]
        return min(margins) if margins else None

    @property
    def total_heat_W(self) -> float | None:  # noqa: N802
        return self.data.get("total_heat_W")

    def metrics(self) -> dict[str, float | str | None]:
        """The headline numbers as one flat row."""

        temperatures = self.temperatures_C
        winding = [temperatures[name] for name in ("winding", "end_winding") if temperatures.get(name) is not None]
        limit = next((part.get("limit_C") for name, part in self.parts.items() if name in ("winding", "end_winding")), None)
        return {
            "status": self.status,
            "hottest_part": self.hottest_part,
            "hottest_C": self.hottest_C,
            "winding_C": max(winding) if winding else None,
            "winding_limit_C": limit,
            "winding_margin_K": self.winding_margin_K,
            "magnets_C": temperatures.get("magnets"),
            "total_heat_W": self.total_heat_W,
        }

    def to_dict(self) -> dict[str, Any]:
        return {"schema": THERMAL_FILE_SCHEMA, "inputs": copy.deepcopy(self.inputs), "thermal": copy.deepcopy(self.data)}

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> ThermalEstimate:
        """Read an estimate written by :meth:`save` or by ``coilem thermal``."""

        loaded = _read_document(path, "thermal estimate")
        data, inputs = loaded.get("thermal"), loaded.get("thermal_inputs", loaded.get("inputs"))
        if loaded.get("schema") not in (THERMAL_FILE_SCHEMA, CLI_THERMAL_SCHEMA) or not isinstance(data, Mapping):
            raise InputError(f"{path}: not a saved thermal estimate", field="path",
                             suggestion="Use a file written by ThermalEstimate.save or `coilem thermal --out`.")
        return cls(data, inputs if isinstance(inputs, Mapping) else None)

    def summary_text(self) -> str:
        """One line for a terminal: the hottest part and the winding's margin, or why there is no estimate."""

        if not self.available:
            return f"no estimate: {self.status_reason}"
        text = f"hottest part is the {PART_NAMES.get(self.hottest_part, self.hottest_part)} at {self.hottest_C:.1f} C"
        margin = self.winding_margin_K
        if margin is not None:
            text += f"; winding {abs(margin):.1f} K {'over' if margin < 0 else 'under'} its limit"
        return text

    def __repr__(self) -> str:
        return f"ThermalEstimate({self.summary_text()})"


def inputs_for_design(config: MotorConfig, *, cooling: str | None, ambient_C: float | None,
                      insulation_class: str | None, inputs: Mapping[str, Any] | None) -> ThermalInputs:
    from backend.rotor_layout import is_outer_rotor

    values = _input_model(outer_rotor=is_outer_rotor(config), aluminium=config.materials.conductor == "aluminum",
                          cooling=cooling, ambient_C=ambient_C, insulation_class=insulation_class, inputs=inputs)
    mechanical = config.solve_params.mechanical_loss_W or 0
    if mechanical > 0 and values.mechanical_split is None:
        raise InputError(
            f"This design has {mechanical:g} W of mechanical loss"
            + (f" at {config.solve_params.mechanical_reference_speed_rpm:g} rpm" if config.solve_params.mechanical_reference_speed_rpm else "")
            + ", and the estimate needs to know which parts it heats.",
            field="thermal.mechanical_split",
            suggestion='Give the shares, which must total 1, for example --thermal \'mechanical_split={"bearings": 1, "housing": 0, "rotor": 0}\'. '
                       "For an outer-rotor motor the housing share heats the mount.",
        )
    return values


def thermal(
    result: Result | str | Path,
    *,
    cooling: str | None = None,
    ambient_C: float | None = None,  # noqa: N803
    insulation_class: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    copper_feedback: bool = True,
) -> ThermalEstimate:
    """Estimate the steady-state temperature of each part of a solved motor.

    Args:
        result: A :class:`Result` from :func:`solve`, or the path of a file
            written by ``Result.save`` or ``coilem solve``. It must come from a
            solve that included the ``losses`` and ``torque`` analyses.
        cooling: ``"still_air"`` (default), ``"forced_air"`` or
            ``"liquid_jacket"``. Anything but still air needs the three
            heat-transfer values and their source in ``inputs``.
        ambient_C: Temperature of the air or coolant that carries the heat away.
        insulation_class: ``"A"``, ``"B"``, ``"F"`` (default) or ``"H"``.
        inputs: Any other thermal input by its name, for example
            ``{"housing_h_W_m2K": 60, "contact_m2K_W": 0.0005}``. An outer-rotor
            motor also takes ``mount_to_ambient_K_W``.
        copper_feedback: Let the copper loss rise with the winding temperature
            until the two agree, as the app does. False keeps the solved loss.

    Returns:
        A :class:`ThermalEstimate`. One whose ``status`` is ``"unavailable"``
        has no temperatures, for example when the motor would settle far too
        hot for the entered cooling; ``status_reason`` says why.

    Raises:
        InputError: The result has no losses or no torque
            (``error_code`` ``THERMAL_LOSSES_MISSING``), a thermal input is
            not accepted (``.field`` is ``thermal.<name>``), or the design has
            mechanical loss and ``inputs`` has no ``mechanical_split`` saying
            which parts it heats.
    """

    from backend.client._solve import prepared_config
    from backend.models import IronLoss
    from backend.thermal_network import thermal_estimate
    from backend.thermal_reporting import rotor_loss_scope_note, thermal_run_losses

    result = _solved_result(result, "thermal")
    summary = result.summary
    config = prepared_config(result.request)
    values = inputs_for_design(config, cooling=cooling, ambient_C=ambient_C, insulation_class=insulation_class, inputs=inputs)
    iron = IronLoss.model_validate(summary["iron_loss"])
    try:
        winding, losses = thermal_run_losses(config, summary, iron)
    except ValueError as exc:
        raise InputError(str(exc), field="result") from exc
    if winding is None or losses is None:
        raise InputError("The winding resistance of this design cannot be formed, so its copper loss is unknown.", field="winding")
    estimate = thermal_estimate(config, values, winding, losses, iron, with_copper_feedback=copper_feedback)
    if note := rotor_loss_scope_note(summary):
        estimate.notes.append(note)
    # The network itself is a few hundred lines of links; scripts read the parts.
    return ThermalEstimate(estimate.model_dump(mode="json", exclude={"network"}), values.model_dump(mode="json"))


def _solved_result(result: Any, function: str) -> Result:
    """The solved result a thermal function starts from, with its design, its torque and its losses."""

    if not isinstance(result, (Result, str, os.PathLike)):
        raise InputError(
            f"{function}() starts from a solved result, not a {type(result).__name__}", field="result",
            suggestion=f"Solve first: coilem.{function}(coilem.solve(motor, analyses=['torque', 'back_emf', 'losses'])).",
        )
    if not isinstance(result, Result):
        if thermal_document_kind(result):
            raise InputError(f"{result}: this file is a {thermal_document_kind(result)}, not a solved result", field="result",
                             suggestion="Give the result written by `coilem solve --out` or Result.save, or the design itself.")
        try:
            result = Result.load(result)
        except OSError as exc:
            raise InputError(f"{result}: cannot read the result file ({exc.strerror or exc})", field="result",
                             error_code="DESIGN_FILE_UNREADABLE") from None
        except (ValueError, KeyError) as exc:
            raise InputError(f"{result}: not a coilEM solve result ({exc})", field="result") from None
    if result.request is None:
        raise InputError("The result does not carry the request it was solved from, so its design is unknown.", field="result",
                         suggestion="Use a result from coilem.solve, Result.save or `coilem solve`.")
    summary = result.summary
    if not summary.get("iron_loss") or summary.get("avg_torque_Nm") is None:
        raise InputError(
            "This result was solved without losses or without torque. The thermal estimate starts from both.",
            field="analyses", error_code="THERMAL_LOSSES_MISSING",
            suggestion="Solve again with the torque and losses analyses, for example --analyses torque,back_emf,losses.",
        )
    return result


def thermal_document_kind(path: str | Path) -> str | None:
    """What a file that one of the thermal commands wrote holds, in words; None for anything else."""

    try:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    schema = loaded.get("schema") if isinstance(loaded, Mapping) else None
    if schema in (THERMAL_FILE_SCHEMA, CLI_THERMAL_SCHEMA):
        return "thermal estimate"
    if schema in (THERMAL_EFFICIENCY_FILE_SCHEMA, CLI_THERMAL_EFFICIENCY_SCHEMA):
        return "efficiency at running temperature"
    return "thermal torque curve" if schema in (THERMAL_CURVE_FILE_SCHEMA, CLI_THERMAL_CURVE_SCHEMA) else None


# -- Efficiency at running temperature ------------------------------------------------------

RunningProgress = Callable[[int, str], None]


class ThermalEfficiency:
    """A solved operating point at the temperatures its own losses give, beside the point as it was solved.

    ``data`` holds the whole result as the app records it and ``inputs`` the
    thermal inputs it used. ``state`` is ``"settled"`` when the losses and the
    temperatures agree with every part within its limit; only then is there an
    ``efficiency_pct``. ``"overheats"``, ``"not_converged"`` and
    ``"unavailable"`` have a ``status_reason``. The result is experimental.
    """

    __slots__ = ("data", "inputs")

    def __init__(self, data: Mapping[str, Any], inputs: Mapping[str, Any] | None = None) -> None:
        if not isinstance(data, Mapping) or data.get("kind") != "running_point":
            raise ValueError("Not a coilEM efficiency at running temperature")
        self.data: dict[str, Any] = dict(data)
        self.inputs: dict[str, Any] = dict(inputs if inputs is not None else data.get("inputs") or {})

    @property
    def status(self) -> str:
        return self.data["status"]

    @property
    def state(self) -> str:
        return self.data["state"]

    @property
    def status_reason(self) -> str:
        return self.data.get("status_reason") or ""

    @property
    def entered(self) -> dict[str, Any]:
        """The run as it was solved: temperatures, torque, powers, efficiency and ``loss_table``."""
        return dict(self.data["entered"])

    @property
    def running(self) -> dict[str, Any] | None:
        """The same values at the running temperatures. None when the calculation gave no such point."""
        return dict(self.data["running"]) if self.data.get("running") else None

    @property
    def efficiency_pct(self) -> float | None:
        """The efficiency at the running temperatures. None unless ``state`` is ``"settled"``."""
        return self.running["efficiency_pct"] if self.running else None

    @property
    def losses(self) -> LossTable | None:
        """Every loss at the running temperatures, as :attr:`Result.losses` has them for the run."""

        from backend.models import LossTable

        return LossTable.model_validate(self.running["loss_table"]) if self.running else None

    def metrics(self) -> dict[str, float | str | None]:
        """The headline numbers as one flat row."""

        running, entered = self.running or {}, self.entered
        table = running.get("loss_table") or {}
        return {
            "status": self.status, "state": self.state, "efficiency_pct": self.efficiency_pct,
            "efficiency_as_solved_pct": entered.get("efficiency_pct"),
            "winding_C": running.get("winding_temperature_C"), "magnets_C": running.get("magnet_temperature_C"),
            "shaft_torque_Nm": running.get("shaft_torque_Nm"), "shaft_power_W": running.get("shaft_power_W"),
            "input_power_W": running.get("input_power_W"), "total_loss_W": table.get("total_loss_W"),
            "field_solves": self.data.get("field_solves"),
        }

    def to_dict(self) -> dict[str, Any]:
        return {"schema": THERMAL_EFFICIENCY_FILE_SCHEMA, "inputs": copy.deepcopy(self.inputs), "efficiency": copy.deepcopy(self.data)}

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> ThermalEfficiency:
        """Read a result written by :meth:`save` or by ``coilem thermal-efficiency``."""

        loaded = _read_document(path, "efficiency at running temperature")
        data, inputs = loaded.get("efficiency"), loaded.get("thermal_inputs", loaded.get("inputs"))
        if loaded.get("schema") not in (THERMAL_EFFICIENCY_FILE_SCHEMA, CLI_THERMAL_EFFICIENCY_SCHEMA) or not isinstance(data, Mapping):
            raise InputError(f"{path}: not a saved efficiency at running temperature", field="path",
                             suggestion="Use a file written by ThermalEfficiency.save or `coilem thermal-efficiency --out`.")
        return cls(data, inputs if isinstance(inputs, Mapping) else None)

    def summary_text(self) -> str:
        """One line for a terminal: the efficiency and the temperatures, or why there is none."""

        running, solved = self.running, self.entered.get("efficiency_pct")
        if self.efficiency_pct is None or running is None:
            return f"no efficiency at running temperature ({self.state.replace('_', ' ')}): {self.status_reason}"
        return (f"{self.efficiency_pct:.1f} % with the winding at {running['winding_temperature_C']:.0f} C and the magnets at "
                f"{running['magnet_temperature_C']:.0f} C" + (f"; {solved:.1f} % as solved" if solved is not None else ""))

    def __repr__(self) -> str:
        return f"ThermalEfficiency({self.summary_text()})"


def thermal_efficiency(
    result: Result | str | Path,
    *,
    cooling: str | None = None,
    ambient_C: float | None = None,  # noqa: N803
    insulation_class: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    on_progress: RunningProgress | None = None,
) -> ThermalEfficiency:
    """The efficiency of a solved motor at the temperatures its own losses give.

    The current, its angle and the speed stay those of the run. The losses give
    the temperatures, the field is solved again with the magnets at theirs, and
    this repeats until they agree: usually one or two more solves, each about as
    long as the run. They run in this Python process. The run's own numbers do
    not change. The result is experimental; see docs/THERMAL_RATING.md.

    Args:
        result: As for :func:`thermal`.
        cooling, ambient_C, insulation_class, inputs: The thermal inputs, as for :func:`thermal`.
        on_progress: ``callback(field_solves, stage)``.

    Raises:
        InputError: As for :func:`thermal`.
        SolveError: A solve started but did not finish.
    """

    from backend.client._solve import _solve_error, _use_script_solve_cache, check_main_module, prepared_config
    from backend.running_point import mesher_note, run_losses, settle_running_point
    from backend.solver import Magneto2DSolver

    result = _solved_result(result, "thermal_efficiency")
    config = prepared_config(result.request)
    values = inputs_for_design(config, cooling=cooling, ambient_C=ambient_C, insulation_class=insulation_class, inputs=inputs)
    try:
        run_losses(config, result.summary)
    except (ValueError, KeyError) as exc:
        raise InputError(str(exc), field="result") from exc
    check_main_module()
    _use_script_solve_cache()
    callback_errors: list[BaseException] = []

    def report(stage: str, solves: int) -> None:
        if on_progress is not None:
            try:
                on_progress(int(solves), stage)
            except BaseException as exc:
                callback_errors.append(exc)
                raise

    solver = Magneto2DSolver(launch_surface=True)
    try:
        point = settle_running_point(config, result.summary, values, solve=solver.numbers_only().solve, progress=report)
    except KeyboardInterrupt:
        solver.cancel_active_solve()
        raise
    except Exception as exc:
        if callback_errors and exc is callback_errors[-1]:
            raise  # The caller's own progress callback raised: it is theirs to see, as in solve().
        raise _solve_error(exc) from exc
    point.mesher_note = mesher_note(point, result.data)
    return ThermalEfficiency(point.model_dump(mode="json", exclude={"thermal": {"network"}}), values.model_dump(mode="json"))


# -- Thermally limited torque curve ---------------------------------------------------------

CURVE_COLUMNS: tuple[str, ...] = ("speed_rpm", "held", "torque_Nm", "current_peak_A", "current_angle_deg", "winding_C", "magnets_C",
                                  "limited_by", "direct_solve", "reason", "magnet_case_C", "magnet_case_torque_Nm")


class ThermalCurve:
    """The torque a motor can hold at each speed within its current, voltage and temperature limits.

    ``data`` holds the whole curve as the app records it and ``inputs`` the
    thermal inputs it used. A speed either holds a torque or has a reason:
    :meth:`rows` gives one flat row per speed. :meth:`efficiency_rows` gives
    the efficiency at the running temperatures for each speed and torque. Both
    are experimental.
    """

    __slots__ = ("data", "inputs")

    def __init__(self, data: Mapping[str, Any], inputs: Mapping[str, Any] | None = None) -> None:
        if not isinstance(data, Mapping) or data.get("kind") != "thermally_limited_rating":
            raise ValueError("Not a coilEM thermal torque curve")
        self.data: dict[str, Any] = dict(data)
        self.inputs: dict[str, Any] = dict(inputs if inputs is not None else data.get("inputs") or {})

    @property
    def limits(self) -> dict[str, Any]:
        return dict(self.data.get("limits") or {})

    @property
    def options(self) -> dict[str, Any]:
        """The cold and hot map temperatures, the map preset and the control rule."""
        return dict(self.data.get("curve_options") or {})

    def rows(self) -> list[dict[str, Any]]:
        """One row per speed: the held torque and what limits it, or the reason there is none."""

        from backend.thermal_reporting import limit_label, missing_speed_label, rating_row_held, read_rating_row

        rows = []
        for saved in self.data.get("points") or []:
            row = read_rating_row(saved)
            held = rating_row_held(saved)
            point = (row.get("point") or {}) if held else {}
            reason = str(row.get("status_reason") or "")
            case = (row.get("user_magnet_case") or {}) if held else {}
            rows.append({
                "speed_rpm": row.get("speed_rpm"), "held": held, "torque_Nm": point.get("torque_Nm"),
                "current_peak_A": point.get("current_peak_A"), "current_angle_deg": point.get("gamma_deg"),
                "winding_C": point.get("winding_temperature_C"), "magnets_C": point.get("magnet_temperature_C"),
                "limited_by": limit_label(row.get("limiting_constraint")) if held else missing_speed_label(reason),
                "direct_solve": point.get("verification_status") if held else None,
                "reason": None if held else reason,
                # With magnet_C given: the same current and angle with the magnets held at that temperature.
                "magnet_case_C": case.get("magnet_temperature_C"),
                "magnet_case_torque_Nm": case.get("torque_Nm") if case.get("status") != "unavailable" else None,
            })
        return rows

    @property
    def held(self) -> list[dict[str, Any]]:
        """The rows of the speeds that hold a torque."""
        return [row for row in self.rows() if row["held"]]

    def efficiency_rows(self) -> list[dict[str, Any]]:
        """One row per speed and torque of the efficiency map at running temperature.

        A row has an efficiency only when the motor can hold that point: its
        temperatures settle within every limit, and the direct solve of its
        speed did not fail. Any other row has a ``reason``. Empty for a curve
        made without the map.
        """

        from backend.running_map_report import running_map_rows

        return running_map_rows(self.data.get("running_map"))

    def metrics(self) -> dict[str, Any]:
        from backend.running_map_report import best_running_efficiency

        rows, held = self.rows(), self.held
        efficient = best_running_efficiency(self.efficiency_rows()) or {}
        best = max(held, key=lambda row: row["torque_Nm"], default=None)
        return {
            "status": self.data.get("status"), "speeds": len(rows), "held_speeds": len(held),
            "highest_held_speed_rpm": max((row["speed_rpm"] for row in held), default=None),
            "highest_torque_Nm": best["torque_Nm"] if best else None,
            "highest_torque_speed_rpm": best["speed_rpm"] if best else None,
            "best_efficiency_pct": efficient.get("efficiency_pct"),
            "best_efficiency_speed_rpm": efficient.get("speed_rpm"),
            "best_efficiency_torque_Nm": efficient.get("torque_Nm"),
            "cancelled": bool(self.data.get("cancelled")),
        }

    def to_dict(self) -> dict[str, Any]:
        return {"schema": THERMAL_CURVE_FILE_SCHEMA, "inputs": copy.deepcopy(self.inputs), "curve": copy.deepcopy(self.data)}

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> ThermalCurve:
        """Read a curve written by :meth:`save` or by ``coilem thermal-curve``."""

        loaded = _read_document(path, "thermal torque curve")
        data, inputs = loaded.get("curve"), loaded.get("thermal_inputs", loaded.get("inputs"))
        if loaded.get("schema") not in (THERMAL_CURVE_FILE_SCHEMA, CLI_THERMAL_CURVE_SCHEMA) or not isinstance(data, Mapping):
            raise InputError(f"{path}: not a saved thermal torque curve", field="path",
                             suggestion="Use a file written by ThermalCurve.save or `coilem thermal-curve --out`.")
        return cls(data, inputs if isinstance(inputs, Mapping) else None)

    def to_csv(self, path: str | Path) -> Path:
        """Write :meth:`rows` as CSV; missing values are empty cells."""

        return _write_rows(path, CURVE_COLUMNS, self.rows())

    def efficiency_to_csv(self, path: str | Path) -> Path:
        """Write :meth:`efficiency_rows` as CSV; missing values are empty cells."""

        from backend.running_map_report import MAP_COLUMNS

        return _write_rows(path, MAP_COLUMNS, self.efficiency_rows())

    def summary_text(self) -> str:
        numbers = self.metrics()
        if not numbers["held_speeds"]:
            first = next((row["reason"] for row in self.rows() if row["reason"]), "no speed was evaluated")
            return f"no speed holds a torque: {first}"
        return (f"{numbers['held_speeds']} of {numbers['speeds']} speeds hold a torque, up to {numbers['highest_held_speed_rpm']:.0f} rpm; "
                f"highest {numbers['highest_torque_Nm']:.4g} N m at {numbers['highest_torque_speed_rpm']:.0f} rpm"
                + (f"; best efficiency at running temperature {numbers['best_efficiency_pct']:.1f} %"
                   if numbers["best_efficiency_pct"] is not None else ""))

    def __repr__(self) -> str:
        return f"ThermalCurve({self.summary_text()})"


def _write_rows(path: str | Path, columns: tuple[str, ...], rows: list[dict[str, Any]]) -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "" if value is None else value for key, value in row.items()})
    return path


def _round_up(value: float, step: float) -> float:
    return math.ceil(value / step - 1e-9) * step


def curve_drive_limits(config: MotorConfig, *, dc_bus_V: float | None = None, peak_current_A: float | None = None,  # noqa: N803
                       continuous_current_A: float | None = None, max_speed_rpm: float | None = None) -> Any:  # noqa: N803
    """The drive limits of a torque curve; what is not given follows the app's defaults for the design.

    A design that carries torque-speed limits (it was saved with a torque-speed
    map set up) uses those. Otherwise the app starts from the design's DC bus
    (48 V when it has none), a continuous current equal to the design's own
    phase current rounded up to 0.5 A in its unit, a peak current of twice
    that, and three times the rated speed (performanceView.ts
    ``defaultDriveLimits``). Currents here are the drive's peak line amperes:
    for a delta winding, √3 times the winding current.
    """

    from pydantic import ValidationError

    from backend.loss_breakdown import phase_current_rms_a
    from backend.models import DriveLimits

    given = {"dc_bus_V": dc_bus_V, "peak_current_A": peak_current_A, "continuous_current_A": continuous_current_A,
             "max_speed_rpm": max_speed_rpm}
    for name, value in given.items():
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise InputError(f"{name}: expected a number", field=name)
    params = config.solve_params
    saved = config.torque_speed_analysis.limits if config.torque_speed_analysis else None
    if saved is not None:
        # A design that carries torque-speed limits uses them, as the app does for a run with a torque-speed map.
        values = saved.model_dump() | {name: value for name, value in given.items() if value is not None}
        if peak_current_A is not None and continuous_current_A is None and values.get("continuous_current_A") is not None:
            values["continuous_current_A"] = min(values["continuous_current_A"], peak_current_A)
        if dc_bus_V is None and params.motor_input_dc_bus_V:
            values["dc_bus_V"] = params.motor_input_dc_bus_V
    else:
        # The drive's line current: a delta winding's line current is √3 times its winding current.
        line_per_winding = math.sqrt(3) if config.winding.connection == "delta" else 1.0
        solved_peak = phase_current_rms_a(config) * math.sqrt(2) * line_per_winding or 10.0
        unit = 1.0 if params.current_amplitude_convention == "peak" else math.sqrt(2)
        if continuous_current_A is None:
            continuous_current_A = _round_up(solved_peak / unit, 0.5) * unit
            if peak_current_A is not None:
                continuous_current_A = min(continuous_current_A, peak_current_A)
        values = {
            "dc_bus_V": dc_bus_V if dc_bus_V is not None else params.motor_input_dc_bus_V or 48.0,
            "peak_current_A": peak_current_A if peak_current_A is not None else 2 * continuous_current_A,
            "continuous_current_A": continuous_current_A,
            "max_speed_rpm": max_speed_rpm if max_speed_rpm is not None else _round_up(3 * max(float(params.rated_speed_rpm), 100.0), 100.0),
        }
    try:
        return DriveLimits.model_validate(values).for_connection(config.winding.connection)
    except ValidationError as exc:
        error = exc.errors()[0]
        field = ".".join(str(part) for part in error["loc"]) or "limits"
        raise InputError(f"{field}: {str(error['msg']).removeprefix('Value error, ')}", field=field) from None


CurveProgress = Callable[[int, int, str], None]
EFFICIENCY_MAP_TORQUES = 13  # The torque steps of the app's map (ThermalRun.tsx).


def thermal_curve(
    motor: Any,
    operating_point: Any = None,
    *,
    cooling: str | None = None,
    ambient_C: float | None = None,  # noqa: N803
    insulation_class: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    dc_bus_V: float | None = None,  # noqa: N803
    peak_current_A: float | None = None,  # noqa: N803
    continuous_current_A: float | None = None,  # noqa: N803
    max_speed_rpm: float | None = None,
    cold_C: float = 20.0,  # noqa: N803
    hot_C: float | None = None,  # noqa: N803
    magnet_C: float | None = None,  # noqa: N803
    control: str | None = None,
    speeds: int = 13,
    preset: str = "preview",
    efficiency_map: bool = True,
    solve_params: Mapping[str, Any] | None = None,
    setup: str | None = None,
    on_progress: CurveProgress | None = None,
) -> ThermalCurve:
    """The torque a motor can hold at each speed within its current, voltage and temperature limits.

    The curve solves two torque-speed maps, one with cold magnets and one with
    hot magnets (58 solves at the ``preview`` preset when none is cached, each
    several times longer when the design asks for rotor iron loss),
    finds the largest torque each speed can hold, then checks that point with
    a direct solve. It takes minutes. Maps are stored in the user data folder
    and reused by later curves and by the app. It always runs in this Python
    process. The curve is experimental; see docs/THERMAL_RATING.md.

    Args:
        motor: A :class:`Motor`, a request mapping, or the path of a design file.
        operating_point: As for :func:`solve`; its current sets the default current limits.
        cooling, ambient_C, insulation_class, inputs: The thermal inputs, as for :func:`thermal`.
        dc_bus_V, peak_current_A, continuous_current_A, max_speed_rpm: Drive limits, currents
            in peak amperes. Defaults follow the app: the design's DC bus, its own
            current as the continuous limit and twice that as the peak, three times its speed.
        cold_C, hot_C: Magnet temperatures of the two maps. ``hot_C`` defaults to the
            magnet grade's highest operating temperature.
        magnet_C: Also report each speed with the magnets held at this temperature.
        control: ``"mtpa"`` or ``"least_loss"``. Defaults to the design's saved
            torque-speed control, or ``"mtpa"``.
        speeds: Number of speeds from zero to ``max_speed_rpm``.
        preset: Map grid, ``"preview"`` or ``"standard"``.
        efficiency_map: Also find the efficiency at the running temperatures over
            speed and torque, as the app does. It needs no more field solves.
            False saves the time of that search.
        on_progress: ``callback(done, total, stage)``.

    Raises:
        InputError: An input is not accepted; ``.field`` names it.
        SolveError: A solve started but did not finish.
    """

    from backend.client._solve import (
        _raise_for_geometry,
        _raise_for_unsolvable,
        _request,
        _solve_error,
        _use_script_solve_cache,
        check_main_module,
        prepared_config,
    )
    from backend.magnet_temperature import magnet_temperature_unavailable_reason
    from backend.solve_workspace import user_data_root
    from backend.solver import Magneto2DSolver
    from backend.temperature_maps import solve_temperature_bracket
    from backend.thermal_rating import hot_map_default_C, thermal_rating

    if isinstance(motor, (str, os.PathLike)) and thermal_document_kind(motor):
        raise InputError(f"{motor}: this file is a {thermal_document_kind(motor)}, not a design", field="motor",
                         suggestion="Give the .coilem design file or a Motor.")
    body, _ = _request(motor, operating_point, solve_params=solve_params, setup=setup)
    config = prepared_config(body)
    values = inputs_for_design(config, cooling=cooling, ambient_C=ambient_C, insulation_class=insulation_class, inputs=inputs)
    limits = curve_drive_limits(config, dc_bus_V=dc_bus_V, peak_current_A=peak_current_A,
                                continuous_current_A=continuous_current_A, max_speed_rpm=max_speed_rpm)
    grade = config.materials.magnet_grade
    if hot_C is None:
        hot_C = hot_map_default_C(grade)  # noqa: N806
    if control is None:
        control = config.torque_speed_analysis.control if config.torque_speed_analysis else "mtpa"
    for name, value in (("cold_C", cold_C), ("hot_C", hot_C), ("magnet_C", magnet_C)):
        missing = value is None and name != "magnet_C"
        if missing or (value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value))):
            raise InputError(f"{name}: expected a temperature in C", field=name)
        reason = magnet_temperature_unavailable_reason(grade, value)
        if reason:
            raise InputError(f"{name}: {reason}", field=name)
    if cold_C >= hot_C:
        raise InputError(f"cold_C: the cold map ({cold_C:g} C) must be colder than the hot map ({hot_C:g} C)", field="cold_C")
    if magnet_C is not None and not cold_C <= magnet_C <= hot_C:
        raise InputError(f"magnet_C: {magnet_C:g} C is outside the two maps ({cold_C:g} to {hot_C:g} C); nothing is read beyond them",
                         field="magnet_C", suggestion="Choose a temperature between cold_C and hot_C, or raise hot_C.")
    if control not in ("mtpa", "least_loss"):
        raise InputError("control: expected mtpa or least_loss", field="control")
    if preset not in ("preview", "standard"):
        raise InputError("preset: expected preview or standard", field="preset")
    if isinstance(speeds, bool) or not isinstance(speeds, int) or not 2 <= speeds <= 61:
        raise InputError("speeds: expected a whole number from 2 to 61", field="speeds")
    if not isinstance(efficiency_map, bool):
        raise InputError("efficiency_map: expected True or False", field="efficiency_map")
    check_main_module()
    _raise_for_unsolvable(config)
    _raise_for_geometry(config)
    _use_script_solve_cache()

    callback_errors: list[BaseException] = []

    def report(stage: str, done: int = 0, total: int = 0) -> None:
        if on_progress is not None:
            try:
                on_progress(int(done), int(total), stage)
            except BaseException as exc:
                callback_errors.append(exc)
                raise

    solver = Magneto2DSolver(launch_surface=True)
    try:
        report("Solving the cold and hot torque-speed maps")
        bracket = solve_temperature_bracket(
            config, cold_C, hot_C, peak_current_A=limits.peak_winding_current_A, solve=solver.numbers_only().solve,
            store_root=user_data_root() / "performance_maps", preset=preset,  # The app's own map store: either reuses the other's maps.
            progress=lambda index, done, total: report(f"Solving the {'hot' if index else 'cold'} map", done + index * total, 2 * total))
        report("Finding the torque each speed can hold")
        rating = thermal_rating(
            bracket, values, limits, control=control, speed_samples=speeds, user_magnet_C=magnet_C, direct_solve=solver.numbers_only().solve,
            running_torque_points=EFFICIENCY_MAP_TORQUES if efficiency_map else 0,
            progress=lambda done, total: report("Checking each speed's limiting point with a direct solve", done, total))
    except KeyboardInterrupt:
        solver.cancel_active_solve()
        raise
    except InputError:
        raise
    except Exception as exc:
        if callback_errors and exc is callback_errors[-1]:
            raise  # The caller's own progress callback raised: it is theirs to see, as in solve().
        raise _solve_error(exc) from exc
    data = rating.model_dump(mode="json")
    data["curve_options"] = {"cold_C": cold_C, "hot_C": hot_C, "magnet_C": magnet_C, "preset": preset, "control": control}
    data["request"] = body
    return ThermalCurve(data, values.model_dump(mode="json"))
