from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Callable
import numpy as np

from PyQt6 import sip
from PyQt6.QtCore import QLocale, QObject, QRunnable, QSize, QThreadPool, Qt, QSettings, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCloseEvent, QDoubleValidator, QPainter, QPalette, QPixmap, QResizeEvent
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QApplication,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QStyle,
    QStyleOptionComboBox,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)

from dpt_extractor.config.loader import AppConfig, load_config
from dpt_extractor.export.excel_export import default_export_path, export_to_excel
from dpt_extractor.export.report_template import (
    DPT_OVERVIEW_IMAGE_PARAM,
    DPT_SLOPE_HEADER_NAMES,
    DptReportConditions,
    ReportConditions,
    SHORT_REPORT_IMAGE_PARAMS,
    ReportWriteSummary,
    ShortReportConditions,
    dpt_report_image_params_for_result,
    dpt_slope_header_label,
    infer_dpt_report_conditions,
    infer_short_report_conditions,
    report_sheet_prefix_for_paths,
    write_report_template,
)
from dpt_extractor.gui.channel_mapping_dialog import resolve_profile
from dpt_extractor.gui.recent_paths import (
    open_dialog_start_dir,
    report_output_path,
    report_template_source_path,
    save_dialog_initial_path,
    set_last_export_path,
    set_last_open_path,
    set_report_output_path,
    set_report_template_source_path,
)
from dpt_extractor.gui.result_table import ResultTable
from dpt_extractor.gui.task_progress import (
    ReportStageBudgetEstimator,
    ReportTimingContext,
    ReportTimingHistory,
    UnitRateEstimator,
    format_duration_ms,
)
from dpt_extractor.gui.theme import (
    DARK_STYLESHEET,
    SUMMARY_STYLE,
    apply_combo_popup_style,
)
from dpt_extractor.gui.waveform_plot import (
    PARAM_FOCUS_ANCHOR_FRACTION,
    PARAM_FOCUS_EVENT_CENTER_FRACTION,
    TURN_ON_CURRENT_FOCUS_MIDPOINT_FRACTION,
    TURN_ON_LS_FOCUS_MIDPOINT_FRACTION,
    TURN_ON_SLOPE_FOCUS_MIDPOINT_FRACTION,
    RR_POWER_FOCUS_MIDPOINT_FRACTION,
    RR_ERR_FOCUS_MIDPOINT_FRACTION,
    RR_TRR_ANCHOR_FRACTION,
    TF_FOCUS_MIDPOINT_FRACTION,
    WaveformPlot,
)
from dpt_extractor.utils.app_paths import (
    commercial_notice_poster_path,
    copy_report_template,
    default_report_template_path,
)
from dpt_extractor.utils.temperature import infer_temperature_token_code
from dpt_extractor.models.channel_mapping import (
    LOGICAL_SIGNAL_KEYS,
    ChannelMapping,
    ChannelMappingStore,
    apply_mapping,
    infer_best_mapping_from_bundle,
    infer_mapping_from_bundle,
    infer_short_circuit_mapping_from_bundle,
    resolve_mapping_conflicts,
    validate_mapping,
)
from dpt_extractor.io.waveform_loader import load_waveform
from dpt_extractor.io.label_mapping import infer_profile_hint_from_labels
from dpt_extractor.io.tek_scope import (
    ScopeViewState,
    read_tektronix_scope,
    shutdown_tektronix_backend,
    sync_tektronix_scope,
)
from dpt_extractor.models.bridge_profile import (
    PHASES,
    BridgeProfile,
    as_short_circuit_profile,
    guess_profile_from_path,
    has_bridge_hint_from_path,
    infer_profile_hint_from_path,
    make_profile,
)
from dpt_extractor.models.results import (
    ExtractResult,
    SHORT_CIRCUIT_TSC_RANGE_DEFAULT,
    power_metric_name,
)
from dpt_extractor.models.slope_range import (
    AUTO_MAX_SLOPE_MODE,
    PERCENTAGE_SLOPE_MODE,
    SLOPE_ROW_KEYS,
    SlopeRange,
    auto_max_slope_range,
    default_slope_ranges,
    normalize_slope_range,
    slope_header_label,
    slope_range_result_label,
)
from dpt_extractor.models.waveform import WaveformBundle, normalize_channel_reference
from dpt_extractor.metrics.iec_windows import (
    EnergyLossMarkers,
    IntegrationWindow,
    eoff_energy_markers,
    eoff_window_scope_example,
    eon_energy_markers,
    eon_window_scope_example,
    err_energy_markers,
    integrate_err_recovery,
    integrate_vi_window,
)
from dpt_extractor.metrics.energy import peak_power_kw
from dpt_extractor.metrics.commutation_inductance import (
    CommutationInductanceContext,
    turn_off_commutation_inductance,
    turn_on_commutation_inductance,
)
from dpt_extractor.metrics.rr_tail import reverse_recovery_tail_end_index
from dpt_extractor.metrics.offset_measurement import (
    OFFSET_MEASUREMENT_BY_KEY,
    OFFSET_RANGE_LABELS,
    auto_offset_measurement_unit,
    calculate_offset_measurement,
    convert_offset_measurement_value,
    normalize_offset_range_key,
    offset_measurement_marker,
    offset_measurement_unit,
)
from dpt_extractor.metrics.slopes import (
    DidtMeasurementContext,
    DidtCrossingResult,
    DvdtMeasurementContext,
    DvdtCrossingResult,
    RrDidtMeasurementContext,
    RrDidtPreparedSeries,
    analyze_rr_recovery_current,
    auto_didt_between_base_top,
    auto_dvdt_between_base_top,
    auto_rr_didt_between_levels,
    auto_rr_didt_between_prepared_levels,
    didt_between_base_top,
    didt_max,
    dvdt_between_base_top,
    dvdt_max,
    prepare_rr_didt_series,
    rr_dvdt_measurement_context,
    rr_didt_between_levels,
    rr_didt_between_prepared_levels,
    rr_didt_measurement_context,
    turn_on_dvdt_measurement_context,
    turn_on_didt_measurement_context,
    turn_off_didt_measurement_context,
    turn_off_dvdt_measurement_context,
)
from dpt_extractor.metrics.default_spans import (
    extreme_display_span_indices,
    stage_union_span_indices,
)


EXTREME_MAX_INTERVAL_NAMES = {
    "Ic_off_max",
    "Vce_off_max",
    "Ic_on_max",
    "Vce_on_max",
    "Vrr",
    "Irr",
}


def _extreme_card_minimum_span_us(
    section: str,
    name: str,
    t0_us: float,
    t1_us: float,
) -> float | None:
    """View span that keeps extreme-card A/B at least 10% inside the view.

    The generic right-priority composition splits the remaining room 30/70,
    so a 10% left margin needs ``span >= 1.5 * (B - A)``.  Cards without an
    A/B pair (or non-extreme cards) keep the historical baseline.
    """

    if name not in EXTREME_MAX_INTERVAL_NAMES:
        return None
    baseline = 2.5 if (section, name) == ("关断过程", "Ic_off_max") else 2.0
    width_us = abs(float(t1_us) - float(t0_us))
    if not np.isfinite(width_us) or width_us <= 0.0:
        return baseline
    # 居中构图 + 两侧各 ≥10%: span ≥ width / (1 - 2*0.10)。
    return max(baseline, width_us / (1.0 - 2.0 * 0.10))


def _stage_union_span_for_trace(
    t: np.ndarray,
    dt: float,
    peak_idx: int,
    stage_lo: int | None,
    stage_hi: int | None,
    *,
    min_span_s: float = 0.0,
    values: np.ndarray | None = None,
    peak_value: float | None = None,
) -> tuple[int, int] | None:
    """Module-level stage-union default A/B span (see the shared helper).

    Cards that keep expressing a physical stage pass their stage bracket so
    the span never collapses to a few tens of nanoseconds when the peak sits
    on an event-window edge; the result is clipped to the available data and
    always contains the peak.
    """

    n = len(t)
    if n < 2:
        return None
    span = stage_union_span_indices(
        int(peak_idx),
        None if stage_lo is None else int(stage_lo),
        None if stage_hi is None else int(stage_hi),
        0,
        n - 1,
        max(float(dt), 1e-15),
        min_span_s=float(min_span_s),
    )
    if span is None:
        return None
    peak_idx = int(peak_idx)
    a_idx, b_idx = int(span[0]), int(span[1])
    # Never let the widened interval include a sample larger than the
    # authoritative peak: the published number is the maximum inside the
    # default A/B interval, so the interval must stay value-neutral.
    if values is not None and peak_value is not None:
        limit = abs(float(peak_value))
        if np.isfinite(limit) and limit > 0.0:
            tol = limit * 1e-9 + 1e-12
            block = np.abs(np.asarray(values, dtype=np.float64)[a_idx : b_idx + 1])
            exceed = np.flatnonzero(block > limit + tol)
            if len(exceed):
                first = a_idx + int(exceed[0])
                last = a_idx + int(exceed[-1])
                if first > peak_idx:
                    b_idx = min(b_idx, first - 1)
                if last < peak_idx:
                    a_idx = max(a_idx, last + 1)
    if b_idx <= a_idx or not (a_idx <= peak_idx <= b_idx):
        return None
    return int(a_idx), int(b_idx)


def _extreme_display_span_for_trace(
    t: np.ndarray,
    dt: float,
    peak_idx: int,
    lo: int,
    hi: int,
) -> tuple[int, int] | None:
    """Module-level peak-centred default A/B span (see the shared helper).

    Kept module-level so lightweight ``MainWindow`` stand-ins used by the
    context unit tests (``SimpleNamespace`` hosts) can exercise the contexts
    without the full window object.
    """

    n = len(t)
    if n < 2:
        return None
    lo = max(0, min(int(lo), n - 2))
    hi = max(lo + 1, min(int(hi), n - 1))
    return extreme_display_span_indices(int(peak_idx), lo, hi, max(float(dt), 1e-15))

# 2026-11-19（用户 #4）：极值卡 A/B 的默认取值区间口径随卡片不同，状态栏文案
# 必须与真实落点一致（审计脚本 role 文案与本表保持同一措辞）。
_MAX_INTERVAL_STATUS_TEXTS = {
    ("开通", "Vce_on_max"): (
        "A=峰值往左≤300ns且不小于Vge开通起点；B=回落首个1.5µs稳态带起点+20ns的取值区间"
    ),
}


def _max_interval_status_text(section: str, name: str) -> str:
    return _MAX_INTERVAL_STATUS_TEXTS.get(
        (section, name), "A/B=峰值左右各300ns的取值区间"
    )

from dpt_extractor.metrics.derived import crosstalk_extrema
from dpt_extractor.metrics.iec_timings import (
    turn_off_ic_fall_window,
    turn_on_ic_top,
    turn_off_timing_instants,
    turn_on_vce_top_from_ic_rise,
    turn_on_timing_instants,
)
from dpt_extractor.utils.signal import crossing_time, smooth, threshold_value
from dpt_extractor.metrics.plateau_level import (
    first_post_edge_stable_band_center_index,
    stable_platform_cursor_range_indices,
    turn_off_delta_vce_blocking_top,
    turn_off_delta_vce_cursor_range_indices,
    turn_off_ic_off_max_cursor_context,
    turn_on_current_hb_ha_window_indices,
    turn_on_vce_stable_cursor_range_indices,
    turn_on_vce_on_max_window_indices,
)
from dpt_extractor.models.test_mode import MODE_UI_LABELS, TestMode, parse_test_mode
from dpt_extractor.pipeline.extract import (
    _turn_on_delta_vce,
    _turn_on_delta_vce_knee_point,
)
from dpt_extractor.pipeline.pulse_sequence import (
    dpt_export_pulse_pairs,
    dpt_export_results,
)
from dpt_extractor.pipeline.run_extract import run_extraction
from dpt_extractor.pipeline.short_circuit_extract import (
    ShortCircuitCurrentCursors,
    find_desat_voltage_channel,
    short_circuit_current_cursors,
    short_circuit_current_percent_cursors,
    short_circuit_desat_cursors,
    short_circuit_energy_peak_value,
    short_circuit_tsc_range_percentages,
    short_circuit_energy_value,
    short_circuit_vpeak_cursors,
)


REPORT_PLOT_CAPTURE_SIZE = QSize(1280, 960)
COMMERCIAL_AUTH_QQ = "3796823"
NONCOMMERCIAL_NOTICE_TITLE = "非商业用途授权提示"
NONCOMMERCIAL_NOTICE_SETTINGS_KEY = "license/noncommercial_notice_shown"
TASK_PROGRESS_TOTAL = 100000
REPORT_PROGRESS_TOTAL = TASK_PROGRESS_TOTAL
REPORT_PROGRESS_TEMPLATE_DONE = 5000
REPORT_PROGRESS_PREPARE_DONE = 15000
REPORT_PROGRESS_CAPTURE_DONE = 55000
REPORT_PROGRESS_WRITE_START = REPORT_PROGRESS_CAPTURE_DONE
REPORT_PROGRESS_WRITE_TEMPLATE_DONE = 57500
REPORT_PROGRESS_WRITE_DATA_DONE = 60000
REPORT_PROGRESS_WRITE_IMAGES_DONE = 80000
REPORT_PROGRESS_WRITE_DONE_CAP = 85000
REPORT_TIMING_SETTINGS_KEY = "task_progress/report_timing_history_v1"
REPORT_TIMING_STAGE_ORDER = (
    "copy-template",
    "prepare",
    "capture",
    "open-workbook",
    "write-data",
    "write-images",
    "finalize-workbook",
    "save-workbook",
)


def report_timing_stage_windows(
    budgets_ms: dict[str, float],
) -> dict[str, tuple[float, float]]:
    """Allocate 1%-99.9% in proportion to predicted stage wall time."""

    durations = {
        stage: max(1.0, float(budgets_ms.get(stage, 1.0)))
        for stage in REPORT_TIMING_STAGE_ORDER
    }
    total = max(1.0, sum(durations.values()))
    cursor = 0.01
    windows: dict[str, tuple[float, float]] = {}
    for stage in REPORT_TIMING_STAGE_ORDER:
        end = cursor + 0.989 * durations[stage] / total
        windows[stage] = (cursor, min(0.999, end))
        cursor = end
    return windows
LOAD_PROGRESS_PARSE_DONE = 35000
LOAD_PROGRESS_MAPPING_DONE = 45000
LOAD_PROGRESS_EXTRACT_DONE = 85000
TEMP_CONDITION_DEFAULTS = {
    "RT": 25.0,
    "HT": 150.0,
    "LT": -40.0,
}
TEMP_CONDITION_SETTINGS_PREFIX = "conditions/temperature/"
TEMP_CODE_SETTINGS_PREFIX = "conditions/temperature_code/"
LAST_PHASE_SETTINGS_KEY = "conditions/last_phase"
LAST_BRIDGE_SETTINGS_KEY = "conditions/last_bridge"
LAST_TEMPERATURE_CODE_SETTINGS_KEY = "conditions/last_temperature_code"
SHORT_CIRCUIT_TSC_RANGE_SETTINGS_KEY = "short_circuit/tsc_range"
SLOPE_RANGES_SETTINGS_KEY = "measurements/slope_ranges_v1"
REPORT_CONDITION_SETTINGS_PREFIX = "conditions/report/"
REPORT_CONDITION_EDIT_TEXT_PADDING = 12
REPORT_CONDITION_EDIT_MIN_WIDTH = 34
DPT_REPORT_CONDITION_FIELDS = (
    ("voltage_v", "Vdc", "V"),
    ("current_a", "Idc", "A"),
    ("rg_on_ohm", "Rg_on", "Ω"),
    ("rg_off_ohm", "Rg_off", "Ω"),
    ("cg_nf", "Cg", "nF"),
)
SHORT_REPORT_CONDITION_FIELDS = (
    ("vce_v", "Vce", "V"),
    ("imax_a", "Imax", "A"),
    ("cdesat_pf", "Cdesat", "pF"),
    ("rdesat_kohm", "Rdesat", "kΩ"),
    ("vdesat_v", "Vdesat", "V"),
)

# 开通过程的三个 IEC 时序卡共用同一张局部观察页。各卡的 A/B 仍然
# 保持自己的语义端点；这里只共享 X 轴页面，便于在 Ton/Td_on/Tr 之间切换。
_TURN_ON_TIMING_LOCAL_VIEW_NAMES = frozenset({"Ton", "Td_on", "Tr"})
_GATE_TIMING_LOCAL_VIEW_NAMES = frozenset({
    ("开通", "Ton"),
    ("开通", "Td_on"),
    ("开通", "Tr"),
    ("关断过程", "Toff"),
    ("关断过程", "Td_off"),
})


def _app_settings() -> QSettings:
    """Create the production settings store; tests may inject an isolated store."""

    return QSettings("DPT", "DPTExtractor")

_REPORT_MANUAL_STATE_ATTRS = (
    "_manual_intervals",
    "_manual_extreme_values",
    "_manual_extreme_references",
    "_manual_short_current",
    "_manual_turn_on_current",
    "_manual_energy",
    "_manual_delta_vce",
    "_manual_waveform_source",
    "_manual_pulse_pair",
    "_manual_dvdt",
    "_manual_didt",
    "_manual_trr_measure",
    "_parameter_local_views",
)


def _readonly_waveform_view(values: np.ndarray) -> np.ndarray:
    """Return a read-only ndarray view without copying waveform samples."""

    view = np.asarray(values).view()
    view.setflags(write=False)
    return view


def _snapshot_waveform_bundle(bundle: WaveformBundle | None) -> WaveformBundle | None:
    """Freeze report-visible bundle state while sharing immutable sample buffers."""

    if bundle is None:
        return None
    return WaveformBundle(
        t=_readonly_waveform_view(bundle.t),
        channels={
            key: _readonly_waveform_view(values)
            for key, values in bundle.channels.items()
        },
        meta=deepcopy(bundle.meta),
    )


def _safe_cleanup_tempdir(tempdir: tempfile.TemporaryDirectory | None) -> None:
    """Best-effort cleanup that must never suppress a report terminal signal."""

    if tempdir is None:
        return
    try:
        tempdir.cleanup()
    except Exception:
        # A report has already succeeded or failed at this point.  Windows can
        # transiently retain a PNG handle; cleanup must not overwrite that
        # authoritative task outcome or leave the GUI permanently busy.
        return


def _same_report_path(first: Path | None, second: Path | None) -> bool:
    """Compare report paths after resolving links and Windows case differences."""

    if first is None or second is None:
        return False
    try:
        first_text = str(first.expanduser().resolve(strict=False))
        second_text = str(second.expanduser().resolve(strict=False))
    except (OSError, RuntimeError):
        first_text = str(first.expanduser().absolute())
        second_text = str(second.expanduser().absolute())
    return first_text.casefold() == second_text.casefold()


def _format_temperature_number(value: float) -> str:
    fv = float(value)
    if abs(fv - round(fv)) < 0.05:
        return str(int(round(fv)))
    return f"{fv:.1f}".rstrip("0").rstrip(".")


def _format_temperature_label(value: float) -> str:
    return f"{_format_temperature_number(value)}℃"


def _nearest_raw_level_crossing_time_us(
    t: np.ndarray,
    values: np.ndarray,
    level: float,
    reference_index: int,
    search_start: int,
    search_end: int,
) -> float | None:
    """Project a detected/averaged level onto the nearest raw-waveform crossing."""

    tt = np.asarray(t, dtype=np.float64)
    yy = np.asarray(values, dtype=np.float64)
    if len(tt) < 2 or len(yy) != len(tt) or not np.isfinite(float(level)):
        return None
    lo = max(0, min(int(search_start), len(tt) - 2))
    hi = max(lo + 1, min(int(search_end), len(tt) - 1))
    ref = max(lo, min(int(reference_index), hi))
    ref_t = float(tt[ref])
    candidates: list[float] = []
    target = float(level)
    for k in range(lo, hi):
        y0, y1 = float(yy[k]), float(yy[k + 1])
        if not (np.isfinite(y0) and np.isfinite(y1)):
            continue
        if y0 == target:
            candidates.append(float(tt[k]))
            continue
        if y1 == target:
            candidates.append(float(tt[k + 1]))
            continue
        if (y0 - target) * (y1 - target) >= 0.0:
            continue
        frac = (target - y0) / (y1 - y0)
        candidates.append(float(tt[k] + frac * (tt[k + 1] - tt[k])))
    if not candidates:
        return None
    return float(min(candidates, key=lambda value: abs(value - ref_t))) * 1e6


class TemperatureSpinBox(QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:  # noqa: N802
        return _format_temperature_number(value)


class ReportConditionEdit(QLineEdit):
    """Compact optional numeric editor used by the report-condition toolbar."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        validator = QDoubleValidator(0.0, 1_000_000_000.0, 6, self)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        validator.setLocale(QLocale.c())
        self.setValidator(validator)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def numeric_value(self) -> float | None:
        text = self.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        return value if math.isfinite(value) and value >= 0.0 else None

    def set_numeric_value(self, value: float | None) -> None:
        if value is None or not math.isfinite(float(value)):
            self.clear()
            return
        self.setText(f"{float(value):g}")


class CenteredComboBox(QComboBox):
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QStylePainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.Text))
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        text = opt.currentText
        opt.currentText = ""
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        text_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            opt,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine,
            text,
        )


class PulseComboBox(CenteredComboBox):
    valueChanged = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(1, 10)
        self.currentIndexChanged.connect(self._emit_value_changed)

    def _emit_value_changed(self, _index: int = 0) -> None:
        self.valueChanged.emit(self.value())

    def setRange(self, minimum: int, maximum: int) -> None:  # noqa: N802
        current = self.value() if self.count() else int(minimum)
        was_blocked = self.blockSignals(True)
        try:
            self.clear()
            for value in range(int(minimum), int(maximum) + 1):
                self.addItem(f"第 {value} 波", value)
            self.setValue(max(int(minimum), min(int(maximum), current)))
        finally:
            self.blockSignals(was_blocked)

    def setMaximum(self, maximum: int) -> None:  # noqa: N802
        self.setRange(1, int(maximum))

    def setValue(self, value: int) -> None:  # noqa: N802
        idx = self.findData(int(value))
        if idx >= 0:
            self.setCurrentIndex(idx)

    def value(self) -> int:
        data = self.currentData()
        return int(data) if data is not None else 1


class ReportProgressPanel(QFrame):
    """Compact task progress readout with percent and ETA."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("reportProgressPanel")
        self._minimum = 0
        self._maximum = 100
        self._value = 0
        self._progress_fraction = 0.0
        self._format = "待命"
        self._busy = False
        self._running = False
        self._eta_active = False
        self._finished_ok = False
        self._task_started = False
        self._eta_estimator = UnitRateEstimator()
        self._report_eta_estimator: ReportStageBudgetEstimator | None = None
        self._density_mode = ""

        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._refresh_readout)

        lay = QHBoxLayout(self)
        lay.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(8)

        self._stage_label = QLabel("任务进度")
        self._stage_label.setObjectName("reportProgressStage")
        self._detail_label = QLabel("待命")
        self._detail_label.setObjectName("reportProgressDetail")
        self._detail_label.setMinimumWidth(62)
        self._detail_label.setMaximumWidth(180)

        self._sep_a = QLabel("|")
        self._sep_a.setObjectName("reportProgressSeparator")
        self._sep_b = QLabel("|")
        self._sep_b.setObjectName("reportProgressSeparator")
        self._sep_c = QLabel("|")
        self._sep_c.setObjectName("reportProgressSeparator")

        self._bar = QProgressBar()
        self._bar.setObjectName("reportProgressTrack")
        self._bar.setTextVisible(False)
        self._bar.setRange(0, 100000)
        self._bar.setValue(0)
        self._bar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._bar.setMinimumWidth(36)

        self._percent_label = QLabel("0.0%")
        self._percent_label.setObjectName("reportProgressPercent")
        self._percent_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._percent_label.setMinimumWidth(74)
        self._eta_label = QLabel("—")
        self._eta_label.setObjectName("reportProgressEta")
        self._eta_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._eta_label.setMinimumWidth(50)
        self._eta_caption = QLabel("当前阶段预计剩余")
        self._eta_caption.setObjectName("reportProgressEtaCaption")

        lay.addWidget(self._stage_label)
        lay.addWidget(self._sep_a)
        lay.addWidget(self._detail_label)
        lay.addWidget(self._sep_b)
        lay.addWidget(self._bar, stretch=1)
        lay.addWidget(self._percent_label)
        lay.addWidget(self._sep_c)
        lay.addWidget(self._eta_caption)
        lay.addWidget(self._eta_label)
        self.setAccessibleName("任务进度")
        self.reset_idle()
        # Start from the smallest valid layout so the parent can allocate a
        # restored-window width before the first real resize event arrives.
        self._apply_density_for_width(0)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_density_for_width(event.size().width())

    def _apply_density_for_width(self, width: int) -> None:
        """Keep the progress readout non-overlapping at restored window widths."""

        width = max(0, int(width))
        if width < 340:
            mode = "tiny"
        elif width < 470:
            mode = "compact"
        elif width < 620:
            mode = "medium"
        else:
            mode = "full"
        if mode == self._density_mode:
            return
        self._density_mode = mode

        full = mode == "full"
        medium = mode == "medium"
        tiny = mode == "tiny"
        show_detail = full or medium
        show_separators = full

        self._detail_label.setVisible(show_detail)
        for separator in (self._sep_a, self._sep_b, self._sep_c):
            separator.setVisible(show_separators)
        self._eta_caption.setVisible(not tiny)
        self._eta_caption.setText(
            "预计剩余"
            if self._report_eta_estimator is not None
            else "当前阶段预计剩余"
            if full
            else "剩余"
        )

        layout = self.layout()
        if layout is not None:
            margin = 6 if tiny else 8 if not full else 10
            layout.setContentsMargins(margin, 0, margin, 0)
            layout.setSpacing(4 if tiny else 6 if not full else 8)

        self._detail_label.setMinimumWidth(50 if medium else 62)
        self._detail_label.setMaximumWidth(108 if medium else 180)
        self._percent_label.setMinimumWidth(56 if tiny else 62 if not full else 74)
        self._eta_label.setMinimumWidth(46 if tiny else 48 if not full else 50)
        self._bar.setMinimumWidth(32 if tiny else 44 if not full else 52)

    def set_stage(self, stage: str) -> None:
        self._stage_label.setText(str(stage or "任务进度"))
        self._refresh_tooltip()

    def begin(self, total: int, label: str, *, stage: str = "任务进度") -> None:
        self._busy = False
        self._running = True
        self._eta_active = False
        self._finished_ok = False
        self._task_started = True
        self._eta_estimator = UnitRateEstimator()
        self._report_eta_estimator = None
        self._eta_caption.setText(
            "当前阶段预计剩余" if self._density_mode == "full" else "剩余"
        )
        self.set_stage(stage)
        # Reset atomically so a previous successful 100% cannot flash while
        # the new task's range is being installed.
        self._minimum = 0
        self._maximum = max(1, int(total))
        self._value = 0
        self._progress_fraction = 0.0
        self.setFormat(label)
        self._timer.start()
        self.show()
        self._refresh_readout()

    def update_progress(
        self,
        value: int,
        total: int,
        label: str,
        *,
        stage: str | None = None,
        eta_phase: str | None = None,
        eta_completed: int = 0,
        eta_total: int = 0,
    ) -> None:
        # A terminal state is immutable.  This also blocks a queued progress
        # signal from the same request from rewriting 100% after ``finished``.
        if not self._running:
            return
        self._busy = False
        self._finished_ok = False
        self._task_started = True
        if stage is not None:
            self.set_stage(stage)
        self._set_running_progress_value(value, total)
        self.setFormat(label)
        self._eta_active = eta_phase is not None
        if eta_phase is not None:
            self._eta_estimator.observe(
                eta_phase,
                int(eta_completed),
                max(0, int(eta_total)),
            )
        self._timer.start()
        self.show()
        self._refresh_readout()

    def begin_report_timing(
        self,
        budgets_ms: dict[str, float],
        stage_windows: dict[str, tuple[float, float]],
        initial_stage: str,
    ) -> None:
        """Attach a whole-task report model to the active progress task."""

        if not self._running:
            return
        self._report_eta_estimator = ReportStageBudgetEstimator(
            budgets_ms,
            stage_windows,
        )
        self._report_eta_estimator.observe(initial_stage)
        self._eta_caption.setText("预计剩余")
        self._refresh_readout()

    def observe_report_timing(
        self,
        stage: str,
        completed: int = 0,
        total: int = 0,
    ) -> None:
        if self._running and self._report_eta_estimator is not None:
            self._report_eta_estimator.observe(stage, completed, total)

    def finish_report_timing(self) -> dict[str, float]:
        if self._report_eta_estimator is None:
            return {}
        durations = self._report_eta_estimator.finish()
        self._report_eta_estimator = None
        return durations

    def update_busy_progress(
        self,
        value: int,
        total: int,
        label: str,
        *,
        stage: str | None = None,
    ) -> None:
        """Atomically publish a completed checkpoint followed by an atomic phase."""

        if not self._running:
            return
        self._busy = True
        self._eta_active = False
        self._finished_ok = False
        self._task_started = True
        if stage is not None:
            self.set_stage(stage)
        self._set_running_progress_value(value, total)
        self._format = str(label or "")
        self._detail_label.setText(self._detail_text(self._format))
        self._detail_label.setToolTip(self._format)
        self._timer.start()
        self.show()
        self._refresh_readout()

    def set_busy(self, label: str, *, stage: str | None = None) -> None:
        if not self._running:
            return
        self._busy = True
        self._eta_active = False
        self._finished_ok = False
        self._task_started = True
        if stage is not None:
            self.set_stage(stage)
        self.setFormat(label)
        self._timer.start()
        self.show()
        self._refresh_readout()

    def _set_running_progress_value(self, value: int, total: int) -> None:
        """Publish a monotonic, non-terminal checkpoint for the active task."""

        new_minimum = 0
        new_maximum = max(1, int(total))
        requested = max(new_minimum, min(int(value), new_maximum))
        requested_fraction = requested / new_maximum
        if self._report_eta_estimator is not None:
            projected = self._report_eta_estimator.projected_fraction()
            if projected is not None:
                requested_fraction = projected
        fraction = max(self._progress_fraction, requested_fraction)

        # One-decimal rendering means 99.95% would round to 100.0%.  Keep all
        # running states at or below 99.9%; only finish(ok=True) may publish
        # the authoritative 100%/0 ms terminal state.
        ceiling = max(
            new_minimum,
            int(math.floor(new_maximum * 0.999 + 1e-12)),
        )
        fraction = min(fraction, 0.999)
        self._progress_fraction = fraction
        next_value = int(round(fraction * new_maximum))
        self._minimum = new_minimum
        self._maximum = new_maximum
        self._value = max(new_minimum, min(next_value, ceiling))

    def finish(self, label: str, *, ok: bool, stage: str | None = None) -> None:
        # The first terminal signal wins.  Duplicate or contradictory queued
        # callbacks must not rewrite a completed task's result.
        if not self._running:
            return
        self._busy = False
        self._running = False
        self._eta_active = False
        self._finished_ok = bool(ok)
        self._task_started = True
        if stage is not None:
            self.set_stage(stage)
        if ok:
            self._progress_fraction = 1.0
            self.setRange(0, 100)
            self.setValue(100)
        self.setFormat(label)
        self._refresh_readout()
        self._timer.stop()
        self.show()

    def reset_idle(self) -> None:
        self._busy = False
        self._running = False
        self._eta_active = False
        self._finished_ok = False
        self._task_started = False
        self._report_eta_estimator = None
        self._progress_fraction = 0.0
        self.set_stage("任务进度")
        self.setRange(0, 100)
        self.setValue(0)
        self.setFormat("待命")
        self._timer.stop()
        self._eta_label.setText("—")
        self.show()

    def setRange(self, minimum: int, maximum: int) -> None:  # noqa: N802
        self._minimum = int(minimum)
        self._maximum = max(int(maximum), self._minimum)
        self._refresh_readout()

    def setValue(self, value: int) -> None:  # noqa: N802
        lo = self._minimum
        hi = self._maximum
        self._value = max(lo, min(int(value), hi))
        self._refresh_readout()

    def setFormat(self, label: str) -> None:  # noqa: N802
        self._format = str(label or "")
        self._detail_label.setText(self._detail_text(self._format))
        self._detail_label.setToolTip(self._format)
        self._refresh_readout()

    def minimum(self) -> int:
        return self._minimum

    def maximum(self) -> int:
        return self._maximum

    def value(self) -> int:
        return self._value

    def format(self) -> str:
        return self._format

    def percent_text(self) -> str:
        return self._percent_label.text()

    def eta_text(self) -> str:
        return self._eta_label.text()

    def eta_caption_text(self) -> str:
        return self._eta_caption.text()

    def detail_text(self) -> str:
        return self._detail_label.text()

    def stage_text(self) -> str:
        return self._stage_label.text()

    def is_busy(self) -> bool:
        return self._busy

    def is_running(self) -> bool:
        return self._running

    def _percent(self) -> float:
        if self._task_started:
            percent = 100.0 * self._progress_fraction
        else:
            span = self._maximum - self._minimum
            if span <= 0:
                return 0.0
            percent = 100.0 * (self._value - self._minimum) / span
        if self._task_started and percent < 100.0:
            return max(1.0, percent)
        return percent

    def _refresh_readout(self) -> None:
        if self._running and self._report_eta_estimator is not None:
            projected = self._report_eta_estimator.projected_fraction()
            if projected is not None:
                projected = max(self._progress_fraction, min(0.999, projected))
                self._progress_fraction = projected
                ceiling = int(math.floor(self._maximum * 0.999 + 1e-12))
                self._value = min(ceiling, int(round(projected * self._maximum)))
        percent = max(0.0, min(100.0, self._percent()))
        self._bar.setRange(0, 100000)
        self._bar.setValue(int(round(percent * 1000.0)))
        self._percent_label.setText(f"{percent:0.1f}%")
        if percent >= 100.0 and not self._running and self._finished_ok:
            eta_text = "0 ms"
        elif not self._running:
            eta_text = "—"
        elif self._report_eta_estimator is not None:
            eta_ms = self._report_eta_estimator.eta_ms()
            if eta_ms is None or eta_ms <= 0.0:
                eta_text = "估算中"
            elif eta_ms < 1000.0:
                eta_text = "<1 s"
            else:
                eta_text = format_duration_ms(eta_ms)
        elif self._busy or not self._eta_active:
            eta_text = "估算中"
        else:
            eta_ms = self._eta_estimator.eta_ms()
            if eta_ms is None or eta_ms <= 0.0:
                eta_text = "估算中"
            elif eta_ms < 1000.0:
                # GUI repaint and queued worker callbacks make millisecond digits
                # look much more precise than they are.  Preserve the useful
                # "finishing within a second" signal without presenting false
                # precision; exact ``0 ms`` remains reserved for success.
                eta_text = "<1 s"
            else:
                eta_text = format_duration_ms(eta_ms)
        self._eta_label.setText(eta_text)
        self._refresh_tooltip()

    def _refresh_tooltip(self) -> None:
        detail = self._format.strip() or self._detail_label.text().strip() or "待命"
        eta_scope = (
            "整个任务预计剩余"
            if self._report_eta_estimator is not None
            else "当前阶段预计剩余"
        )
        eta_note = (
            "预计剩余时间由本机同类报告分阶段历史耗时并结合当前进度校正"
            if self._report_eta_estimator is not None
            else "预计剩余时间仅按当前同质阶段估算"
        )
        description = (
            f"{self.stage_text()}：{detail}\n"
            f"进度 {self.percent_text()}；{eta_scope} {self.eta_text()}\n"
            f"百分比表示整个后台任务进度；{eta_note}"
        )
        self.setToolTip(description)
        self.setAccessibleDescription(description)

    @staticmethod
    def _format_duration_ms(ms: float) -> str:
        return format_duration_ms(ms)

    @staticmethod
    def _detail_text(label: str) -> str:
        text = str(label or "").strip()
        text = re.sub(r"[.。…]+$", "", text)
        replacements = (
            ("准备读取原始数据", "准备读取"),
            ("读取原始数据", "读取"),
            ("解析波形数据", "解析波形"),
            ("读取完成，正在识别通道", "识别通道"),
            ("识别通道", "识别通道"),
            ("通道识别完成，正在计算参数", "参数计算"),
            ("执行参数计算", "参数计算"),
            ("参数计算完成，准备刷新界面", "刷新界面"),
            ("正在刷新界面并绘制波形", "绘制波形"),
            ("刷新界面", "刷新界面"),
            ("绘制波形", "绘制波形"),
            ("导入完成", "导入完成"),
            ("导入失败", "导入失败"),
            ("准备报告截图", "准备截图"),
            ("准备报告文件", "准备报告"),
            ("报告文件已就绪，准备分析数据", "分析数据"),
            ("报告数据准备完成，准备截图", "准备截图"),
            ("截图完成，准备写入 Excel", "准备写入 Excel"),
            ("正在打开并写入 Excel", "写入 Excel"),
            ("正在写入 Excel", "写入 Excel"),
            ("复制模板", "复制模板"),
            ("写入完成 100%", "完成"),
            ("写入失败", "失败"),
        )
        for source, target in replacements:
            if text.startswith(source):
                return target
        return text or "待命"


def _configure_combo_popup(combo: QComboBox) -> None:
    apply_combo_popup_style(combo)


def _infer_temp_code_from_path(path: str) -> str | None:
    for part in reversed([p for p in re.split(r"[\\/]+", str(path)) if p]):
        stem = Path(part).stem.upper()
        for code in TEMP_CONDITION_DEFAULTS:
            if re.search(rf"(?<![A-Z0-9]){code}(?![A-Z0-9])", stem):
                return code
        numeric_code = infer_temperature_token_code(stem)
        if numeric_code is not None:
            return numeric_code
    return None


def _profile_from_path_with_fallback(
    path: str,
    fallback: BridgeProfile,
) -> BridgeProfile:
    phase_hint, bridge_hint = infer_profile_hint_from_path(path)
    return make_profile(
        phase_hint or fallback.phase,
        bridge_hint or fallback.bridge,
    )


def commercial_authorization_message() -> str:
    return (
        "DPT 仅允许个人学习、研究、测试以及非商业组织使用。\n\n"
        "未经版权方书面授权，禁止任何商业使用，包括但不限于：\n"
        "1. 销售本软件、打包版或修改版；\n"
        "2. 集成到商业产品、商业服务或内部收费平台；\n"
        "3. 作为商业项目交付内容、外包成果或验收工具；\n"
        "4. 提供营利性托管、代运行、培训交付或商业目的再分发。\n\n"
        f"如需商业使用、商业集成或商务授权，请通过 QQ {COMMERCIAL_AUTH_QQ} 联系项目维护者。"
    )


@dataclass
class _WaveformLoadOutcome:
    path: str
    bundle: WaveformBundle
    guessed: BridgeProfile
    profile: BridgeProfile
    inferred: ChannelMapping | None
    inferred_source: str
    mapping_custom: bool
    result: ExtractResult | None
    short_circuit_not_ready: bool
    extraction_error: str
    load_ms: float
    extract_ms: float


def _profile_for_test_mode(profile: BridgeProfile, cfg: AppConfig) -> BridgeProfile:
    if parse_test_mode(cfg.test_mode.mode) == TestMode.SHORT_CIRCUIT:
        return as_short_circuit_profile(profile)
    return profile


@dataclass
class _AutoProfileCandidate:
    profile: BridgeProfile
    inferred: ChannelMapping | None
    inferred_source: str
    result: ExtractResult
    score: float


def _score_auto_dpt_profile(result: ExtractResult) -> float:
    score = 0.0
    if result.detected_pulse_count > 0:
        score += min(float(result.detected_pulse_count), 2.0)
    if abs(float(result.vdc)) > 20.0:
        score += 2.0
    ioff = abs(float(result.turn_off.ic_off_max))
    ion = abs(float(result.turn_on.turn_on_current))
    if ioff > 20.0:
        score += 2.0
        if ion > 20.0:
            rel = abs(ioff - ion) / max(ioff, ion, 1.0)
            score += max(0.0, 10.0 - 20.0 * rel)
            if (
                float(result.turn_off.ic_off_max) * float(result.turn_on.turn_on_current)
                >= 0.0
            ):
                score += 1.0
            else:
                score -= 4.0
        else:
            score -= 10.0
    else:
        score -= 4.0
    if result.turn_off.eoff > 0.01:
        score += 1.0
    if result.turn_on.eon > 0.01:
        score += 1.0
    if result.reverse_recovery.err > 0.01:
        score += 0.5
    if result.single_pulse_mode:
        score -= 2.0
    return score


def _auto_dpt_profile_candidate(
    bundle: WaveformBundle,
    cfg: AppConfig,
    phase: str,
    bridge: str,
    *,
    prefer_labels: bool = False,
) -> _AutoProfileCandidate | None:
    base_profile = make_profile(phase, bridge)
    inferred, inferred_source = infer_best_mapping_from_bundle(
        bundle,
        bridge,
        prefer_labels=prefer_labels,
    )
    profile = apply_mapping(base_profile, inferred) if inferred is not None else base_profile
    try:
        result = run_extraction(bundle, profile, cfg)
    except Exception:  # noqa: BLE001
        return None
    return _AutoProfileCandidate(
        profile=profile,
        inferred=inferred,
        inferred_source=inferred_source,
        result=result,
        score=_score_auto_dpt_profile(result),
    )


def _select_ambiguous_bridge_dpt_profile(
    path: str,
    bundle: WaveformBundle,
    cfg: AppConfig,
    guessed: BridgeProfile,
    *,
    ignore_path_bridge_hint: bool = False,
    prefer_labels: bool = False,
    progress_callback: Callable[[int, int], None] | None = None,
) -> _AutoProfileCandidate | None:
    if not ignore_path_bridge_hint and has_bridge_hint_from_path(path):
        return None
    candidates: list[_AutoProfileCandidate] = []
    bridges = list(
        dict.fromkeys(
            [guessed.bridge, "lower" if guessed.bridge == "upper" else "upper"]
        )
    )
    total_bridges = max(1, len(bridges))
    for idx, bridge in enumerate(bridges, start=1):
        candidate = _auto_dpt_profile_candidate(
            bundle,
            cfg,
            guessed.phase,
            bridge,
            prefer_labels=prefer_labels,
        )
        if candidate is not None:
            candidates.append(candidate)
        if progress_callback is not None:
            progress_callback(idx, total_bridges)
    if not candidates:
        return None
    return max(candidates, key=lambda item: item.score)


def _compute_waveform_load_outcome(
    path: str,
    cfg: AppConfig,
    progress_callback: Callable[[int, int, str, str, int, int], None] | None = None,
    *,
    fallback_profile: BridgeProfile | None = None,
    waveform_reader: Callable[[Callable[[int, int, str], None]], WaveformBundle]
    | None = None,
) -> _WaveformLoadOutcome:
    profile_hint_path = path

    def emit_progress(
        value: int,
        label: str,
        *,
        eta_phase: str = "",
        eta_completed: int = 0,
        eta_total: int = 0,
    ) -> None:
        if progress_callback is not None:
            progress_callback(
                value,
                TASK_PROGRESS_TOTAL,
                label,
                eta_phase,
                eta_completed,
                eta_total,
            )

    def emit_waveform_progress(done: int, total: int, label: str) -> None:
        total_i = max(1, int(total))
        done_i = max(0, min(int(done), total_i))
        value = int(round(LOAD_PROGRESS_PARSE_DONE * done_i / total_i))
        emit_progress(
            value,
            label,
            eta_phase="load-waveform-channels",
            eta_completed=done_i,
            eta_total=total_i,
        )

    emit_progress(0, "读取原始数据...")
    load_t0 = time.perf_counter()
    if waveform_reader is None:
        bundle = load_waveform(path, progress_callback=emit_waveform_progress)
    else:
        bundle = waveform_reader(emit_waveform_progress)
        idn_fields = tuple(
            part.strip() for part in bundle.meta.instrument_idn.split(",")
        )
        model = idn_fields[1] if len(idn_fields) > 1 else bundle.meta.model
        serial = idn_fields[2] if len(idn_fields) > 2 else ""
        path = "_".join(part for part in (model, serial) if part) + ".scope"
    load_t1 = time.perf_counter()
    emit_progress(LOAD_PROGRESS_PARSE_DONE, "读取完成，正在识别通道...")

    if fallback_profile is None:
        guessed = guess_profile_from_path(profile_hint_path)
    else:
        guessed = _profile_from_path_with_fallback(
            profile_hint_path,
            fallback_profile,
        )
    scope_phase_hint: str | None = None
    scope_bridge_hint: str | None = None
    mapping_store = ChannelMappingStore()
    source_path = bundle.meta.source_path or path
    current_scope_mapping = (
        mapping_store.get(
            guessed.phase,
            guessed.bridge,
            source_path=source_path,
        )
        if bundle.meta.source_kind == "scope"
        else None
    )
    if bundle.meta.source_kind == "scope" and current_scope_mapping is None:
        scope_phase_hint, scope_bridge_hint = infer_profile_hint_from_labels(
            bundle.meta.channel_labels
        )
        guessed = make_profile(
            scope_phase_hint or guessed.phase,
            scope_bridge_hint or guessed.bridge,
        )
    base_profile = make_profile(guessed.phase, guessed.bridge)
    custom_mapping = mapping_store.get(
        guessed.phase,
        guessed.bridge,
        source_path=source_path,
    )
    mapping_custom = custom_mapping is not None
    profile = (
        apply_mapping(base_profile, custom_mapping)
        if custom_mapping is not None
        else base_profile
    )
    inferred = None
    inferred_source = ""
    mode = parse_test_mode(cfg.test_mode.mode)
    if custom_mapping is None:
        if mode == TestMode.SHORT_CIRCUIT:
            inferred = infer_short_circuit_mapping_from_bundle(bundle, guessed.bridge)
            inferred_source = "label" if inferred is not None else ""
            if inferred is not None:
                profile = apply_mapping(as_short_circuit_profile(base_profile), inferred)
            else:
                profile = as_short_circuit_profile(profile)
        else:
            inferred, inferred_source = infer_best_mapping_from_bundle(
                bundle,
                guessed.bridge,
                prefer_labels=bundle.meta.source_kind == "scope",
            )
            if inferred is not None:
                profile = apply_mapping(base_profile, inferred)
    else:
        profile = _profile_for_test_mode(profile, cfg)
    emit_progress(LOAD_PROGRESS_MAPPING_DONE, "通道识别完成，正在计算参数...")

    extract_t0 = time.perf_counter()
    extraction_error = ""
    try:
        if mode == TestMode.OFFSET_MEASUREMENT:
            result = None
            short_circuit_not_ready = False
        elif mode == TestMode.DPT and custom_mapping is None:
            extract_span = LOAD_PROGRESS_EXTRACT_DONE - LOAD_PROGRESS_MAPPING_DONE

            def _emit_candidate_progress(done_idx: int, total_idx: int) -> None:
                step_val = LOAD_PROGRESS_MAPPING_DONE + int(
                    round(extract_span * 0.8 * done_idx / max(1, total_idx))
                )
                emit_progress(
                    min(step_val, LOAD_PROGRESS_EXTRACT_DONE),
                    "执行参数计算...",
                    eta_phase="load-extract-candidates",
                    eta_completed=done_idx,
                    eta_total=total_idx,
                )

            selected = _select_ambiguous_bridge_dpt_profile(
                profile_hint_path,
                bundle,
                cfg,
                guessed,
                ignore_path_bridge_hint=(
                    bundle.meta.source_kind == "scope"
                    and scope_bridge_hint is None
                ),
                prefer_labels=bundle.meta.source_kind == "scope",
                progress_callback=_emit_candidate_progress,
            )
            if selected is not None:
                profile = selected.profile
                inferred = selected.inferred
                inferred_source = selected.inferred_source
                result = selected.result
                guessed = make_profile(guessed.phase, profile.bridge)
            else:
                emit_progress(
                    LOAD_PROGRESS_MAPPING_DONE + int(round(extract_span * 0.5)),
                    "执行参数计算...",
                )
                result = run_extraction(bundle, profile, cfg)
            short_circuit_not_ready = False
        else:
            result = run_extraction(bundle, profile, cfg)
            short_circuit_not_ready = False
    except Exception as exc:
        result = None
        short_circuit_not_ready = False
        extraction_error = str(exc) or exc.__class__.__name__
    extract_t1 = time.perf_counter()
    emit_progress(LOAD_PROGRESS_EXTRACT_DONE, "参数计算完成，准备刷新界面...")

    return _WaveformLoadOutcome(
        path=path,
        bundle=bundle,
        guessed=guessed,
        profile=profile,
        inferred=inferred,
        inferred_source=inferred_source,
        mapping_custom=mapping_custom,
        result=result,
        short_circuit_not_ready=short_circuit_not_ready,
        extraction_error=extraction_error,
        load_ms=(load_t1 - load_t0) * 1000.0,
        extract_ms=(extract_t1 - extract_t0) * 1000.0,
    )


class _WaveformLoadSignals(QObject):
    progress = pyqtSignal(int, int, int, str, str, int, int)
    finished = pyqtSignal(int, object)
    failed = pyqtSignal(int, str, str)


class _WaveformLoadTask(QRunnable):
    def __init__(
        self,
        request_id: int,
        path: str,
        cfg: AppConfig,
        fallback_profile: BridgeProfile | None = None,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.path = path
        self.cfg = cfg
        self.fallback_profile = fallback_profile
        self.signals = _WaveformLoadSignals()

    def run(self) -> None:
        try:
            outcome = _compute_waveform_load_outcome(
                self.path,
                self.cfg,
                fallback_profile=self.fallback_profile,
                progress_callback=lambda value, total, label, eta_phase, eta_completed, eta_total: self.signals.progress.emit(
                    self.request_id,
                    value,
                    total,
                    label,
                    eta_phase,
                    eta_completed,
                    eta_total,
                ),
            )
        except Exception as exc:
            self.signals.failed.emit(self.request_id, self.path, str(exc))
            return
        self.signals.finished.emit(self.request_id, outcome)


class _ScopeLoadTask(QRunnable):
    def __init__(
        self,
        request_id: int,
        cfg: AppConfig,
        profile_code: str,
        fallback_profile: BridgeProfile | None = None,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.cfg = cfg
        self.profile_code = profile_code
        self.fallback_profile = fallback_profile
        self.signals = _WaveformLoadSignals()

    def run(self) -> None:
        try:
            outcome = _compute_waveform_load_outcome(
                f"{self.profile_code}_USB_示波器",
                self.cfg,
                fallback_profile=self.fallback_profile,
                progress_callback=lambda value, total, label, eta_phase, eta_completed, eta_total: self.signals.progress.emit(
                    self.request_id,
                    value,
                    total,
                    label,
                    eta_phase,
                    eta_completed,
                    eta_total,
                ),
                waveform_reader=lambda progress: read_tektronix_scope(
                    progress_callback=progress
                ),
            )
        except Exception as exc:
            self.signals.failed.emit(self.request_id, "scope://usb", str(exc))
            return
        self.signals.finished.emit(self.request_id, outcome)


class _ScopeSyncSignals(QObject):
    finished = pyqtSignal(int)
    failed = pyqtSignal(int, str)


class _ScopeSyncTask(QRunnable):
    def __init__(
        self,
        request_id: int,
        resource: str,
        state: ScopeViewState,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.resource = resource
        self.state = state
        self.signals = _ScopeSyncSignals()

    def run(self) -> None:
        try:
            sync_tektronix_scope(self.resource, self.state)
        except Exception as exc:
            self.signals.failed.emit(self.request_id, str(exc))
            return
        self.signals.finished.emit(self.request_id)


class _ReportWriteSignals(QObject):
    progress = pyqtSignal(int, int, int, str)
    finished = pyqtSignal(int, object, float)
    failed = pyqtSignal(int, str)


class _ReportPrepareSignals(QObject):
    progress = pyqtSignal(int, int, int, str)
    finished = pyqtSignal(int, object)
    failed = pyqtSignal(int, str)


def _report_image_result_index(
    results: list[ExtractResult],
    current_result: ExtractResult,
) -> int:
    current_pair = (
        int(current_result.off_pulse_index),
        int(current_result.on_pulse_index),
    )
    for index, result in enumerate(results):
        if (
            int(result.off_pulse_index),
            int(result.on_pulse_index),
        ) == current_pair:
            return index
    return 0


def _report_slope_header_labels(
    slope_ranges: dict[str, SlopeRange] | None,
) -> dict[str, str]:
    """按冻结的斜率取值范围生成六条报告表头。

    auto_max（自动最大斜率）写回基线表头原文（dv/dt(V/ns)、Dvdt_max(V/ns) 等），
    因此"先按区间模式写过、再切最大值写同一份报告"时不会残留旧区间标注。
    """

    defaults = default_slope_ranges()
    current = slope_ranges or defaults
    labels: dict[str, str] = {}
    for row_key in DPT_SLOPE_HEADER_NAMES:
        slope_range = current.get(row_key) or defaults[row_key]
        labels[row_key] = dpt_slope_header_label(row_key, slope_range)
    return labels


class _ReportPrepareTask(QRunnable):
    """在后台准备报告数据行，避免多脉冲重复提取阻塞界面。"""

    def __init__(
        self,
        request_id: int,
        bundle: WaveformBundle | None,
        profile: BridgeProfile,
        cfg: AppConfig,
        current_result: ExtractResult,
        temperature_code: str | None = None,
        temperature_labels: dict[str, str] | None = None,
        phase_code: str | None = None,
        slope_ranges: dict[str, SlopeRange] | None = None,
        manual_state: dict[str, object] | None = None,
        active_metric: tuple[str, str] | None = None,
        active_slope_param: tuple[str, str] | None = None,
        display_state: dict[str, object] | None = None,
        report_conditions: ReportConditions | None = None,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.bundle = _snapshot_waveform_bundle(bundle)
        self.profile = profile
        self.cfg = deepcopy(cfg)
        self.current_result = deepcopy(current_result)
        self.temperature_code = temperature_code
        self.temperature_labels = dict(temperature_labels or {})
        self.phase_code = phase_code
        self.slope_ranges = deepcopy(slope_ranges or cfg.slope_ranges)
        self.manual_state = deepcopy(manual_state or {})
        self.active_metric = deepcopy(active_metric)
        self.active_slope_param = deepcopy(active_slope_param)
        self.display_state = deepcopy(display_state or {})
        self.report_conditions = deepcopy(
            report_conditions
            if report_conditions is not None
            else ShortReportConditions()
            if current_result.short_circuit_mode
            else DptReportConditions()
        )
        self.signals = _ReportPrepareSignals()

    def run(self) -> None:
        try:
            result = self.current_result
            if (
                self.bundle is None
                or result.short_circuit_mode
                or result.single_pulse_mode
                or result.detected_pulse_count <= 2
            ):
                rows = [result]
                self.signals.progress.emit(
                    self.request_id,
                    1,
                    1,
                    "报告数据准备完成",
                )
            else:
                rows = dpt_export_results(
                    self.bundle,
                    self.profile,
                    self.cfg,
                    result,
                    progress_callback=lambda done, total: self.signals.progress.emit(
                        self.request_id,
                        done,
                        total,
                        f"分析脉冲组合 {done}/{total}",
                    ),
                )
                # Report truth for the currently selected pulse pair is the
                # exact page snapshot captured when the operator clicked
                # ``写入报告``.  Even if pulse-sequence preparation changes in
                # the future, it must never replace that row with a fresh
                # automatic extraction.
                current_pair = (
                    int(result.off_pulse_index),
                    int(result.on_pulse_index),
                )
                for index, row in enumerate(rows):
                    if (
                        int(row.off_pulse_index),
                        int(row.on_pulse_index),
                    ) == current_pair:
                        rows[index] = deepcopy(result)
                        break
                else:
                    rows.append(deepcopy(result))
        except Exception as exc:
            self.signals.failed.emit(self.request_id, str(exc))
            return
        self.signals.finished.emit(self.request_id, rows)


@dataclass
class _ReportPageState:
    bundle: WaveformBundle | None
    profile: BridgeProfile
    cfg: AppConfig
    result: ExtractResult | None
    slope_ranges: dict[str, SlopeRange]
    manual_state: dict[str, object]
    active_metric: tuple[str, str] | None
    active_slope_param: tuple[str, str] | None
    display_state: dict[str, object]


@dataclass
class _ReportCaptureState:
    request_id: int
    tempdir: tempfile.TemporaryDirectory
    directory: Path
    params: tuple[tuple[str, str], ...]
    results: list[ExtractResult]
    old_x: list[float]
    old_y: list[float]
    capture_start: int
    capture_span: int
    capture_size: QSize
    temperature_code: str
    temperature_labels: dict[str, str]
    phase_code: str
    report_conditions: ReportConditions
    image_result_index: int
    capture_page: _ReportPageState
    restore_page: _ReportPageState
    snapshot_active: bool = False
    index: int = 0
    images: dict[tuple[str, str], Path] | None = None


class _ReportWriteTask(QRunnable):
    def __init__(
        self,
        request_id: int,
        result: ExtractResult | list[ExtractResult],
        report_path: Path,
        images: dict[tuple[str, str], Path],
        tempdir: tempfile.TemporaryDirectory,
        target_screen_width_px: int | None,
        temperature_labels: dict[str, str],
        temperature_code: str | None = None,
        phase_code: str | None = None,
        image_result_index: int = 0,
        report_conditions: ReportConditions | None = None,
        sheet_prefix: str | None = None,
        slope_header_labels: dict[str, str] | None = None,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.result = result
        self.report_path = report_path
        self.images = images
        self.tempdir = tempdir
        self.target_screen_width_px = target_screen_width_px
        self.temperature_labels = dict(temperature_labels)
        self.temperature_code = temperature_code
        self.phase_code = phase_code
        self.image_result_index = int(image_result_index)
        self.sheet_prefix = sheet_prefix
        self.slope_header_labels = dict(slope_header_labels or {})
        result0 = result[0] if isinstance(result, list) else result
        self.report_conditions = deepcopy(
            report_conditions
            if report_conditions is not None
            else ShortReportConditions()
            if result0.short_circuit_mode
            else DptReportConditions()
        )
        self.signals = _ReportWriteSignals()

    def run(self) -> None:
        t0 = time.perf_counter()
        try:
            summary = write_report_template(
                self.result,
                self.report_path,
                images=self.images,
                target_screen_width_px=self.target_screen_width_px,
                temperature_labels=self.temperature_labels,
                temperature_code=self.temperature_code,
                phase_code=self.phase_code,
                image_result_index=self.image_result_index,
                report_conditions=self.report_conditions,
                sheet_prefix=self.sheet_prefix,
                slope_header_labels=self.slope_header_labels,
                progress_callback=lambda value, total, label: self.signals.progress.emit(
                    self.request_id,
                    value,
                    total,
                    label,
                ),
            )
        except PermissionError as exc:
            _safe_cleanup_tempdir(self.tempdir)
            self.signals.failed.emit(
                self.request_id,
                "无法保存报告文件，通常是这个 .xlsx 正在被 Excel 打开或没有写入权限。\n"
                "请先关闭该报告文件，再点击“写入报告”。\n\n"
                f"文件:\n{self.report_path}\n\n"
                f"错误:\n{exc}",
            )
            return
        except Exception as exc:
            _safe_cleanup_tempdir(self.tempdir)
            self.signals.failed.emit(self.request_id, str(exc))
            return
        _safe_cleanup_tempdir(self.tempdir)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.signals.finished.emit(self.request_id, summary, elapsed_ms)


class _MainWindowApiBridge:
    """把 ``MainWindow`` 的自动化入口收敛成 ``invoke(action, params)`` 门面。

    ``service.gui_*`` 的七个命令都经由本类。调用者是 HTTP 后台线程，因此
    除 ``write_report`` 外的动作全部经 :func:`gui_host.call_sync` 回到 Qt
    主线程执行——在 HTTP 线程直接碰控件必然崩。

    ``write_report`` 是唯一的两段式动作：**发起**回主线程，**等待终态**留在
    当前线程阻塞。若把等待也塞进主线程，Qt 事件循环会等自己，截图用的
    ``QTimer.singleShot`` 与 QRunnable 回执永远发不出来。
    """

    __slots__ = ("_window",)

    def __init__(self, window: "MainWindow") -> None:
        self._window = window

    # ------------------------------------------------------------ 入口

    def invoke(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        payload = dict(params or {})
        if str(action) == "write_report":
            return self._write_report(payload, timeout)
        from dpt_extractor.api import gui_host

        return gui_host.call_sync(
            self._sync_job(str(action), payload), timeout=timeout
        )

    # ------------------------------------------------------------ 同步动作

    def _sync_job(self, action: str, payload: dict[str, Any]) -> Any:
        def run() -> dict[str, Any]:
            if action == "set_template":
                path = payload.get("path")
                if not path:
                    raise ValueError("缺少必填参数 path")
                return self._set_paths(template=str(path))
            if action == "set_output":
                path = payload.get("path")
                if not path:
                    raise ValueError("缺少必填参数 path")
                return self._set_paths(output=str(path))
            if action == "load_file":
                path = payload.get("path")
                if not path:
                    raise ValueError("缺少必填参数 path")
                # 相别/桥臂的应用、以及失败回滚都在 api_load_file 内部完成：
                # 只有它知道加载失败时该把下拉框/温度/工况上下文恢复成什么。
                return self._window.api_load_file(
                    str(path),
                    test_mode=payload.get("test_mode"),
                    phase=payload.get("phase"),
                    bridge=payload.get("bridge"),
                )
            if action == "set_temperature":
                return self._window.api_set_temperature(
                    payload.get("code"), payload.get("value")
                )
            if action == "set_report_conditions":
                # 工况命令的 payload 本身就是「字段: 值」字典，没有外层包装键。
                return self._window.api_set_report_conditions(payload)
            if action == "get_report_context":
                return self._window.api_get_report_context()
            raise ValueError(f"未知的 GUI 桥接动作：{action}")

        return run

    def _set_paths(
        self, *, template: str | None = None, output: str | None = None
    ) -> dict[str, Any]:
        window = self._window
        tpl = (
            Path(template).expanduser()
            if template
            else window._report_template_source_path
        )
        out = Path(output).expanduser() if output else window._report_output_path
        # 与文件对话框同一条硬约束：模板源与输出不能是同一个文件，
        # 否则写报告会把自己的输入覆盖掉。
        if tpl is not None and out is not None and tpl.resolve() == out.resolve():
            raise ValueError("报告模板源不能与报告输出路径相同")
        return window.api_set_report_paths(template=template, output=output)

    # ------------------------------------------------------------ 两段式写报告

    def _write_report(
        self, payload: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        from dpt_extractor.api import gui_host

        wait_s = max(5.0, float(payload.get("timeout") or timeout))
        waiter = gui_host.GuiReportWaiter()
        # 发起阶段回主线程；异常原样上抛，由 service 包成 ApiError。
        started = gui_host.call_sync(
            lambda: self._window.api_begin_write_report(waiter), timeout=30.0
        )
        if not started.get("started"):
            # 该分支里 api_begin_write_report 已自行 _notify_api_report，
            # 静默计数与 waiter 都已收尾，此处只需把失败原因抛出去。
            raise RuntimeError(started.get("error") or "报告流水线未能启动")
        # 等待必须留在当前（HTTP）线程：回到主线程阻塞会让 Qt 事件循环
        # 等自己，截图 QTimer 与 QRunnable 回执永远发不出来。
        if not waiter.done.wait(wait_s):
            # 标记放弃让迟到终态静默丢弃；同时必须回主线程释放
            # _api_report_waiter 占位与 _api_silent 计数，否则后续每一次
            # write_report 都会被「已有 API 报告写入正在进行」永久档死
            # （180 例批量实测：首例超时后余下 44 例全灭于此）。
            waiter.abandoned = True
            try:
                gui_host.call_sync(
                    lambda: self._window._abandon_api_report(waiter), timeout=15.0
                )
            except Exception:
                # 主线程拿不到也必须让超时本身抛出去，不吞原始错误。
                pass
            raise TimeoutError(f"报告写入超时（{wait_s:.0f}s）")
        if not waiter.ok:
            raise RuntimeError(waiter.error or "报告写入失败")
        return dict(waiter.result)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DPT 双脉冲参数提取工具")
        self.resize(1280, 800)
        self.setMinimumSize(960, 620)
        stylesheet = DARK_STYLESHEET + SUMMARY_STYLE
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet)
        self.setStyleSheet(stylesheet)

        self.cfg: AppConfig = load_config()
        self.bundle: WaveformBundle | None = None
        self.profile: BridgeProfile = self._load_last_profile_selection()
        self.result: ExtractResult | None = None
        self._current_path: str = ""
        self._report_template_source_path: Path | None = report_template_source_path()
        self._report_output_path: Path | None = report_output_path()
        # API 自动化驱动期间非零：抑制模态弹窗，改走状态栏与完成信箱。
        self._api_silent = 0
        # 当前 API 报告写入请求的完成信箱，由 gui_write_report 阻塞等待。
        self._api_report_waiter: Any = None
        # 内嵌 API 的跨线程派发器与桥接门面；仅在 start_api_server 成功时赋值，
        # 这里先钉住字段，避免关闭路径读到未定义属性。
        self._api_dispatcher: Any = None
        self._api_bridge: Any = None
        self._channel_store = ChannelMappingStore()
        self._mapping_custom = False
        self._slope_ranges = self._load_slope_ranges()
        self.cfg.slope_ranges = dict(self._slope_ranges)
        self.cfg.short_circuit_tsc_range = self._load_short_circuit_tsc_range()
        # 记忆每个参数手动调整的光标区间（µs），再次点击时恢复而非回退默认窗口
        self._manual_intervals: dict[tuple[str, str], tuple[float, float]] = {}
        # Maximum 类参数：保存用户手动拖动的主横向光标值 (line_value, metric_value)
        self._manual_extreme_values: dict[tuple[str, str], tuple[float, float]] = {}
        # DPT 极值参数的 Ha/Hb 显示参考线。Hb 不改变参数值，但仍是用户
        # 明确调整的参数光标，切换卡片后必须与 Ha 一起原样恢复。
        self._manual_extreme_references: dict[
            tuple[str, str], tuple[float, float]
        ] = {}
        # 短路 Imax/Tsc：保存 A/B 时刻 + Hb/Ha 电平 (µs, µs, A, A)
        self._manual_short_current: dict[
            tuple[str, str], tuple[float, float, float, float]
        ] = {}
        # 开通电流：保存 A/B 时刻 + Hb/Ha 电平 (µs, µs, A, A)
        self._manual_turn_on_current: tuple[float, float, float, float] | None = None
        # Eoff/Eon 四光标 (A_t, B_t, Ha_v, Hb_a)
        self._manual_energy: dict[tuple[str, str], tuple[float, float, float, float]] = {}
        # ΔVce 四光标状态 (A_t, B_t, Ha_v, Hb_v)，再次点击时恢复
        self._manual_delta_vce: dict[tuple[str, str], tuple[float, float, float, float]] = {}
        # 手动光标绑定的波形源路径；换文件后不再恢复旧光标位置
        self._manual_waveform_source: str = ""
        # 同一原始记录的不同脉冲组合互不复用手调状态。
        self._manual_pulse_pair: tuple[int, int] | None = None
        # dv/dt、di/dt：段窗 (µs,µs) + Ha Top + Hb Base
        self._manual_dvdt: dict[tuple[str, str], tuple[float, float, float, float]] = {}
        self._manual_didt: dict[tuple[str, str], tuple[float, float, float, float]] = {}
        # Trr：Ha、Hb、A/B (µs)、尖峰索引（与 Irr 区间模式分离）
        self._manual_trr_measure: tuple[float, float, float, float, int | None] | None = None
        self._offset_measurements: list[tuple[str, str, str]] = []
        self._offset_cursor_window_us: tuple[float, float] | None = None
        self._offset_cursor_waveform_source: str = ""
        self._pre_offset_cursor_type: str | None = None
        self._pre_offset_cursor_linked: bool | None = None
        self._active_slope_param: tuple[str, str] | None = None
        # Main-owned identity of the parameter whose interaction context is
        # currently shown.  ResultTable updates its selection before invoking
        # our click callback, so its active row cannot distinguish a same-row
        # re-click from a switch.  Keep this separate identity to preserve an
        # intentional local X pan only for the same parameter.
        self._active_parameter_context_key: tuple[str, str] | None = None
        self._load_request_id = 0
        self._load_tasks: dict[int, QRunnable] = {}
        self._scope_sync_request_id = 0
        self._scope_sync_tasks: dict[int, _ScopeSyncTask] = {}
        self._pending_parameter_local_view_restore: tuple[
            tuple[str, str], tuple[float, float]
        ] | None = None
        # Exact local X page owned by each parameter.  Switching cards is a
        # read-only navigation action: it must not discard the page the user
        # arranged for the card they are leaving.  This cache is cleared with
        # the other manual state on a new waveform or explicit recalculation.
        self._parameter_local_views: dict[
            tuple[str, str], tuple[float, float]
        ] = {}
        # Read-only automatic cursor geometry, keyed by current bundle/result
        # identity.  Parameter-card clicks may ask for the same context several
        # times (interval, focus, Ha/Hb); never repeat plateau scans for them.
        self._default_cursor_context_cache: dict[tuple[object, ...], object] = {}
        self._report_request_id = 0
        self._report_prepare_tasks: dict[int, _ReportPrepareTask] = {}
        self._report_tasks: dict[int, _ReportWriteTask] = {}
        self._report_capture_state: _ReportCaptureState | None = None
        self._report_progress_active = False
        self._task_progress_owner: str | None = None
        self._report_timing_history = ReportTimingHistory.from_json(
            _app_settings().value(
                REPORT_TIMING_SETTINGS_KEY,
                "",
            )
        )
        self._active_report_timing_context: ReportTimingContext | None = None
        self._report_writes_this_session = 0
        self._report_operation_active = False
        self._report_interaction_locked = False
        self._report_toolbar_enabled_states: list[tuple[QWidget, bool]] = []
        self._report_focus_policies: list[tuple[QWidget, Qt.FocusPolicy]] = []
        self._report_result_table_enabled = True
        self._report_waveform_mouse_transparent = False
        self._report_splitter_mouse_transparent = False
        # Keep all application background work in pools owned by this window.
        # QThreadPool.globalInstance() outlives the last window and can keep the
        # Python process alive invisibly after the user closes the application.
        self._load_pool = QThreadPool(self)
        self._load_pool.setMaxThreadCount(
            max(1, QThreadPool.globalInstance().maxThreadCount())
        )
        self._scope_io_pool = QThreadPool(self)
        self._scope_io_pool.setMaxThreadCount(1)
        self._background_shutdown_complete = False
        self._license_notice_dialog: QDialog | None = None
        self._license_notice_timer = QTimer(self)
        self._license_notice_timer.setSingleShot(True)
        self._license_notice_timer.timeout.connect(self._show_first_run_license_notice)
        self._temperature_context = self.profile.bridge
        self._temperature_values = self._load_temperature_values(
            self._temperature_context
        )
        self._last_temperature_code = self._load_last_temperature_code(
            self._temperature_context
        )
        self._report_condition_context: tuple[str, str] | None = None

        self._build_ui()
        self.result_table.set_range_handler(self._on_slope_range_changed)
        self.result_table.set_short_circuit_tsc_range_handler(
            self._on_short_circuit_tsc_range_changed
        )
        self.result_table.set_eoff_pre_handler(self._on_eoff_pre_changed)
        self.result_table.set_value_click_handler(self._on_result_value_clicked)
        self.result_table.set_offset_measurement_add_handler(
            self._on_offset_measurement_add_requested
        )
        self.result_table.set_offset_measurement_delete_handler(
            self._on_offset_measurement_delete_requested,
            self._on_offset_measurement_delete_all_requested,
        )
        self.result_table.set_offset_measurement_update_handler(
            self._on_offset_measurement_update_requested
        )
        self.result_table.set_slope_ranges(self._slope_ranges)
        # 持久 A/B 光标：global 模式拖动时显示测量读数；横向 Ha/Hb 同步
        self.wave_plot.set_global_cursor_handler(self._on_global_cursors_moved)
        self.wave_plot.set_horizontal_cursor_handler(self._on_horizontal_cursors_moved)
        self.wave_plot.set_view_range_handler(self._on_waveform_view_range_changed)
        self.wave_plot.channelMappingRequested.connect(
            self._on_waveform_channel_mapping_requested
        )
        self.wave_plot.channelLabelChanged.connect(
            self._on_waveform_channel_label_changed
        )
        self.wave_plot.channelUnitChanged.connect(
            self._on_waveform_channel_unit_changed
        )
        self.wave_plot.channelInversionChanged.connect(
            self._on_waveform_channel_inversion_changed
        )
        self.wave_plot.scopeZoomSyncRequested.connect(
            self._on_plot_zoom_sync_requested
        )
        self._license_notice_timer.start(0)

    def _build_ui(self) -> None:
        self.wave_plot = WaveformPlot()

        self.toolbar = QFrame()
        self.toolbar.setObjectName("toolbar")
        tb_root = QVBoxLayout(self.toolbar)
        tb_root.setContentsMargins(6, 4, 6, 5)
        tb_root.setSpacing(4)

        self.lbl_current_file = QLabel("未加载文件")
        self.lbl_current_file.setObjectName("currentFileTitle")
        self.lbl_current_file.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.lbl_current_file.setSizePolicy(
            QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Fixed,
        )
        self.lbl_current_file.setToolTip("待处理数据原始文件名")
        self.lbl_top_status = QLabel("请读取示波器或打开 Tektronix TSS 会话文件")
        self.lbl_top_status.setObjectName("topStatusInfo")
        self.lbl_top_status.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.lbl_top_status.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.report_progress = ReportProgressPanel()
        self.report_progress.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        self.btn_scope = QPushButton("读取示波器")
        self.btn_scope.setObjectName("primaryButton")
        self.btn_scope.clicked.connect(self._read_scope_waveform)

        self.btn_open = QPushButton("打开 TSS")
        self.btn_open.setToolTip("支持 Tektronix TSS 会话文件")
        self.btn_open.clicked.connect(self._open_waveform)

        self.combo_phase = CenteredComboBox()
        self.combo_phase.setMinimumContentsLength(4)
        for p in PHASES:
            self.combo_phase.addItem(f"{p}相", p)
        phase_index = self.combo_phase.findData(self.profile.phase)
        if phase_index >= 0:
            self.combo_phase.setCurrentIndex(phase_index)
        _configure_combo_popup(self.combo_phase)
        self.combo_phase.currentIndexChanged.connect(self._on_phase_bridge_changed)

        self.combo_bridge = CenteredComboBox()
        self.combo_bridge.setMinimumContentsLength(4)
        self.combo_bridge.addItem("上桥", "upper")
        self.combo_bridge.addItem("下桥", "lower")
        bridge_index = self.combo_bridge.findData(self.profile.bridge)
        if bridge_index >= 0:
            self.combo_bridge.setCurrentIndex(bridge_index)
        _configure_combo_popup(self.combo_bridge)
        self.combo_bridge.currentIndexChanged.connect(self._on_phase_bridge_changed)

        self.combo_temp = CenteredComboBox()
        self.combo_temp.setObjectName("tempSelector")
        for code in TEMP_CONDITION_DEFAULTS:
            self.combo_temp.addItem(code, code)
        temp_index = self.combo_temp.findData(self._last_temperature_code)
        if temp_index >= 0:
            self.combo_temp.setCurrentIndex(temp_index)
        _configure_combo_popup(self.combo_temp)
        self.combo_temp.setToolTip(
            "当前报告温度工况；加载时按路径识别，手动选择后以当前选择为准"
        )
        self.combo_temp.currentIndexChanged.connect(self._on_temperature_changed)

        self.spin_temp_value = TemperatureSpinBox()
        self.spin_temp_value.setObjectName("tempValue")
        self.spin_temp_value.setRange(-100.0, 250.0)
        self.spin_temp_value.setDecimals(1)
        self.spin_temp_value.setSingleStep(1.0)
        self.spin_temp_value.setSuffix(" ℃")
        self.spin_temp_value.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin_temp_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_temp_value.setToolTip(
            "自定义当前工况温度；写入报告时采用，单位固定为 ℃"
        )
        self.spin_temp_value.setValue(
            self._temperature_values[self._last_temperature_code]
        )
        self.spin_temp_value.valueChanged.connect(self._on_temperature_value_changed)

        self.report_condition_group = QFrame()
        self.report_condition_group.setObjectName("reportConditions")
        report_condition_layout = QHBoxLayout(self.report_condition_group)
        report_condition_layout.setContentsMargins(6, 2, 6, 2)
        report_condition_layout.setSpacing(3)
        self.lbl_report_conditions = QLabel("工况")
        self.lbl_report_conditions.setObjectName("reportConditionsTitle")
        report_condition_layout.addWidget(self.lbl_report_conditions)
        self._report_condition_edits: list[ReportConditionEdit] = []
        self._report_condition_field_labels: list[QLabel] = []
        self._report_condition_unit_labels: list[QLabel] = []
        self._report_condition_edit_width_budget = 0
        self._report_condition_edit_min_width = REPORT_CONDITION_EDIT_MIN_WIDTH
        for _key, label_text, unit_text in DPT_REPORT_CONDITION_FIELDS:
            label = QLabel(label_text)
            label.setObjectName("reportConditionLabel")
            edit = ReportConditionEdit()
            edit.setObjectName("reportConditionValue")
            unit = QLabel(unit_text)
            unit.setObjectName("reportConditionUnit")
            report_condition_layout.addWidget(label)
            report_condition_layout.addWidget(edit)
            report_condition_layout.addWidget(unit)
            edit.textChanged.connect(self._update_report_condition_edit_widths)
            edit.editingFinished.connect(self._save_current_report_conditions)
            self._report_condition_edits.append(edit)
            self._report_condition_field_labels.append(label)
            self._report_condition_unit_labels.append(unit)

        self.btn_recalc = QPushButton("重新计算")
        self.btn_recalc.setToolTip("按当前设置重新计算全部参数")
        self.btn_recalc.clicked.connect(lambda: self._recalculate(reset_manual=True))
        self.btn_export = QPushButton("导出 Excel")
        self.btn_export.setToolTip("导出当前结果到 Excel")
        self.btn_export.clicked.connect(self._export_excel)
        self.btn_select_report_template = QPushButton("加载模板")
        self.btn_select_report_template.clicked.connect(self._select_report_template)
        self.btn_select_report_output = QPushButton("报告位置")
        self.btn_select_report_output.clicked.connect(self._select_report_output_path)
        self.btn_write_report = QPushButton("写入报告")
        self.btn_write_report.setObjectName("accentButton")
        self.btn_write_report.setToolTip("将当前结果写入已设置的项目报告文件")
        self.btn_write_report.clicked.connect(self._write_report_template)
        self._update_report_template_tooltip()
        self._update_report_output_tooltip()

        self.lbl_map_status = QLabel("")
        self.lbl_map_status.setStyleSheet("color:#f9e2af;font-size:11px;")
        self.lbl_map_status.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        row_title = QHBoxLayout()
        row_title.setSpacing(6)
        row_title.addWidget(self.lbl_current_file)
        row_title.addWidget(self.lbl_top_status, stretch=3)
        row_title.addWidget(self.report_progress, stretch=2)

        row_controls = QHBoxLayout()
        row_controls.setSpacing(5)
        row_controls.addWidget(self.btn_scope)
        row_controls.addWidget(self.btn_open)
        self.lbl_phase = QLabel("相别")
        row_controls.addWidget(self.lbl_phase)
        row_controls.addWidget(self.combo_phase)
        self.lbl_bridge = QLabel("桥臂")
        row_controls.addWidget(self.lbl_bridge)
        row_controls.addWidget(self.combo_bridge)
        self.lbl_temp = QLabel("温度")
        row_controls.addWidget(self.lbl_temp)
        row_controls.addWidget(self.combo_temp)
        row_controls.addWidget(self.spin_temp_value)
        row_controls.addWidget(self.lbl_map_status)
        row_controls.addWidget(self.report_condition_group, stretch=1)
        row_controls.addWidget(self.btn_recalc)
        row_controls.addWidget(self.btn_export)
        row_controls.addWidget(self.btn_select_report_template)
        row_controls.addWidget(self.btn_select_report_output)
        row_controls.addWidget(self.btn_write_report)
        row_report_conditions = QHBoxLayout()
        row_report_conditions.setSpacing(5)
        self._toolbar_primary_row = row_controls
        self._toolbar_report_condition_row = row_report_conditions
        self._report_condition_in_primary_row = True
        self.lbl_test_mode = QLabel("测试模式")
        self.lbl_test_mode.setObjectName("testModeTitle")
        self.lbl_test_mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.combo_test_mode = CenteredComboBox()
        self.combo_test_mode.setObjectName("testModeSelector")
        for mode in (
            TestMode.DPT,
            TestMode.SHORT_CIRCUIT,
            TestMode.OFFSET_MEASUREMENT,
        ):
            self.combo_test_mode.addItem(MODE_UI_LABELS[mode], mode.value)
        _configure_combo_popup(self.combo_test_mode)
        idx = self.combo_test_mode.findData(
            parse_test_mode(self.cfg.test_mode.mode).value
        )
        if idx >= 0:
            self.combo_test_mode.setCurrentIndex(idx)
        self.combo_test_mode.setMinimumContentsLength(8)
        self.combo_test_mode.setMaximumWidth(112)
        self.combo_test_mode.setToolTip("双脉冲、短路与偏移测量使用独立流程")
        self.combo_test_mode.currentIndexChanged.connect(self._on_test_mode_changed)

        pulse_sep = QFrame()
        pulse_sep.setFrameShape(QFrame.Shape.VLine)
        pulse_sep.setStyleSheet("color:#45475a;")

        self.lbl_pulse_count = QLabel("共 -- 波")
        self.lbl_pulse_count.setObjectName("pulseCount")
        self.lbl_pulse_count.setStyleSheet("color:#a6adc8;font-size:11px;")

        self.lbl_off_pulse = QLabel("关断")
        self.lbl_off_pulse.setObjectName("calcBadge")
        self.spin_off_pulse = PulseComboBox()
        self.spin_off_pulse.setObjectName("pulseSelector")
        self.spin_off_pulse.setRange(1, 10)
        self.spin_off_pulse.setValue(self.cfg.pulse_selection.off_pulse)
        self.spin_off_pulse.setFixedWidth(92)
        _configure_combo_popup(self.spin_off_pulse)
        self.spin_off_pulse.setToolTip("取第 N 个门极脉冲的关断沿")

        self.lbl_on_pulse = QLabel("开通")
        self.lbl_on_pulse.setObjectName("calcBadge")
        self.spin_on_pulse = PulseComboBox()
        self.spin_on_pulse.setObjectName("pulseSelector")
        self.spin_on_pulse.setRange(1, 10)
        self.spin_on_pulse.setValue(self.cfg.pulse_selection.on_pulse)
        self.spin_on_pulse.setFixedWidth(92)
        _configure_combo_popup(self.spin_on_pulse)
        self.spin_on_pulse.setToolTip(
            "取第 N 个门极脉冲的开通沿；可与关断同波（分析该脉冲的开通与关断）"
        )

        self.spin_off_pulse.valueChanged.connect(self._on_pulse_spin_changed)
        self.spin_on_pulse.valueChanged.connect(self._on_pulse_spin_changed)

        self.context_menu_selector = self._build_context_menu_selector()
        self.param_calc_group = self._build_parameter_calc_group()
        self.test_mode_group = self._build_test_mode_group()

        self._pulse_toolbar_widgets = (
            self.param_calc_group,
            self.lbl_pulse_count,
            self.lbl_off_pulse,
            self.spin_off_pulse,
            self.lbl_on_pulse,
            self.spin_on_pulse,
        )

        row_tools = QHBoxLayout()
        row_tools.setSpacing(5)
        row_tools_left = QHBoxLayout()
        row_tools_left.setContentsMargins(0, 0, 0, 0)
        row_tools_left.setSpacing(5)
        row_tools_left.addWidget(self.context_menu_selector)
        row_tools_left.addWidget(
            self.param_calc_group,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row_tools_left.addStretch(1)

        row_tools_right = QHBoxLayout()
        row_tools_right.setContentsMargins(0, 0, 0, 0)
        row_tools_right.setSpacing(5)
        row_tools_right.addStretch(1)
        row_tools_right.addWidget(
            self.test_mode_group,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )

        row_tools.addLayout(row_tools_left, stretch=0)
        row_tools.addLayout(row_tools_right, stretch=1)

        self._toolbar_rows = (
            row_title,
            row_controls,
            row_report_conditions,
            row_tools,
        )
        self._toolbar_tool_sections = (
            row_tools_left,
            row_tools_right,
        )
        self._toolbar_density_bucket: str | None = None
        self._toolbar_text_mode: str | None = None

        tb_root.addLayout(row_title)
        tb_root.addLayout(row_controls)
        tb_root.addLayout(row_report_conditions)
        tb_root.addLayout(row_tools)

        self.result_table = ResultTable()
        self.result_table.set_temperature_labels(self._temperature_display_labels())

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("mainSplitter")
        self.splitter.addWidget(self.wave_plot)
        self.splitter.addWidget(self.result_table)
        self.splitter.setStretchFactor(0, 5)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setHandleWidth(8)
        self._split_ratio = 0.74
        self._splitter_user_moved = False
        self.splitter.setSizes([1036, 364])
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        splitter = self.splitter

        pane_policy = QSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        pane_policy.setHeightForWidth(False)
        self.wave_plot.setSizePolicy(pane_policy)
        self.result_table.setSizePolicy(pane_policy)
        self.wave_plot.setMinimumWidth(360)
        self.result_table.setMinimumWidth(280)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        layout.addWidget(self.toolbar)
        layout.addWidget(splitter, stretch=1)
        self.setCentralWidget(root)
        self._status_bar = QStatusBar()
        self._status_bar.messageChanged.connect(self._on_status_message_changed)
        self.setStatusBar(self._status_bar)
        self._status_bar.hide()
        self.statusBar().showMessage("请打开 Tektronix TSS 会话文件")
        self._apply_toolbar_density(self.width() or 1400)
        self._apply_test_mode_ui()

    def _on_status_message_changed(self, message: str) -> None:
        if not hasattr(self, "lbl_top_status"):
            return
        text = self._top_status_display_text(message)
        self.lbl_top_status.setText(text)
        self.lbl_top_status.setToolTip(message or text)

    def _top_status_display_text(self, message: str) -> str:
        text = str(message or "").strip()
        if not text:
            return "就绪"
        file_name = Path(self._current_path).name if self._current_path else ""
        if file_name:
            for prefix in (
                f"已加载: {file_name}  |  ",
                f"已加载: {file_name} | ",
                f"正在后台加载: {file_name}",
            ):
                if text.startswith(prefix):
                    stripped = text[len(prefix) :].strip()
                    return stripped or text
        return text

    def _license_settings(self) -> QSettings:
        return _app_settings()

    def _should_show_license_notice(self) -> bool:
        raw = self._license_settings().value(
            NONCOMMERCIAL_NOTICE_SETTINGS_KEY, False, type=bool
        )
        return not bool(raw)

    def _mark_license_notice_shown(self) -> None:
        settings = self._license_settings()
        settings.setValue(NONCOMMERCIAL_NOTICE_SETTINGS_KEY, True)
        settings.sync()

    def _load_temperature_values(self, bridge: str) -> dict[str, float]:
        settings = _app_settings()
        values = dict(TEMP_CONDITION_DEFAULTS)
        for code, default in TEMP_CONDITION_DEFAULTS.items():
            raw = settings.value(
                f"{TEMP_CONDITION_SETTINGS_PREFIX}{bridge}/{code}",
                settings.value(f"{TEMP_CONDITION_SETTINGS_PREFIX}{code}", default),
            )
            try:
                values[code] = float(raw)
            except (TypeError, ValueError):
                values[code] = float(default)
        return values

    def _load_last_profile_selection(self) -> BridgeProfile:
        settings = _app_settings()
        phase = str(settings.value(LAST_PHASE_SETTINGS_KEY, "U") or "U").upper()
        bridge = str(
            settings.value(LAST_BRIDGE_SETTINGS_KEY, "upper") or "upper"
        ).lower()
        if phase not in PHASES:
            phase = "U"
        if bridge not in {"upper", "lower"}:
            bridge = "upper"
        return make_profile(phase, bridge)

    def _load_last_temperature_code(self, bridge: str) -> str:
        settings = _app_settings()
        raw = settings.value(f"{TEMP_CODE_SETTINGS_PREFIX}{bridge}", None)
        if raw is None:
            other_bridge = "lower" if bridge == "upper" else "upper"
            other_raw = settings.value(
                f"{TEMP_CODE_SETTINGS_PREFIX}{other_bridge}",
                None,
            )
            raw = (
                settings.value(LAST_TEMPERATURE_CODE_SETTINGS_KEY, "RT")
                if other_raw is None
                else "RT"
            )
        code = str(raw or "RT").upper()
        return code if code in TEMP_CONDITION_DEFAULTS else "RT"

    def _save_current_temperature_context(self) -> None:
        bridge = self._temperature_context
        if not bridge:
            return
        code = self._current_temperature_code()
        settings = _app_settings()
        settings.setValue(f"{TEMP_CODE_SETTINGS_PREFIX}{bridge}", code)
        for temp_code, value in self._temperature_values.items():
            settings.setValue(
                f"{TEMP_CONDITION_SETTINGS_PREFIX}{bridge}/{temp_code}",
                float(value),
            )
        settings.sync()

    def _switch_temperature_context(self) -> None:
        bridge = str(self.combo_bridge.currentData() or "upper").lower()
        if bridge == self._temperature_context:
            return
        self._save_current_temperature_context()
        self._temperature_context = bridge
        self._temperature_values = self._load_temperature_values(bridge)
        code = self._load_last_temperature_code(bridge)
        self._last_temperature_code = code
        self._set_temperature_code(code)

    def _save_current_setup_selection(self) -> None:
        phase = str(self.combo_phase.currentData() or "U").upper()
        bridge = str(self.combo_bridge.currentData() or "upper").lower()
        if phase not in PHASES or bridge not in {"upper", "lower"}:
            return
        self._save_current_temperature_context()
        settings = _app_settings()
        settings.setValue(LAST_PHASE_SETTINGS_KEY, phase)
        settings.setValue(LAST_BRIDGE_SETTINGS_KEY, bridge)
        settings.sync()

    def _load_short_circuit_tsc_range(self) -> str:
        raw = _app_settings().value(
            SHORT_CIRCUIT_TSC_RANGE_SETTINGS_KEY,
            SHORT_CIRCUIT_TSC_RANGE_DEFAULT,
        )
        _start, _end, normalized = short_circuit_tsc_range_percentages(str(raw))
        return normalized

    def _load_slope_ranges(self) -> dict[str, SlopeRange]:
        defaults = default_slope_ranges()
        raw = _app_settings().value(SLOPE_RANGES_SETTINGS_KEY, "")
        try:
            stored = json.loads(str(raw)) if str(raw).strip() else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            return defaults
        if not isinstance(stored, dict):
            return defaults

        restored = dict(defaults)
        allowed_references = {"plateau", "peak", "top", "idm", "if_irm"}
        allowed_directions = {"rise", "fall"}
        allowed_modes = {PERCENTAGE_SLOPE_MODE, AUTO_MAX_SLOPE_MODE}
        for key, fallback in defaults.items():
            item = stored.get(key)
            if not isinstance(item, dict):
                continue
            try:
                selection_mode = str(
                    item.get("selection_mode", fallback.selection_mode)
                )
                if selection_mode not in allowed_modes:
                    continue
                if selection_mode == AUTO_MAX_SLOPE_MODE:
                    # Automatic percentages are waveform results, not user
                    # settings.  Persist only the selected automatic mode.
                    restored[key] = auto_max_slope_range(key)
                    continue
                start_pct = float(item["start_pct"])
                end_pct = float(item["end_pct"])
                if not (
                    math.isfinite(start_pct)
                    and math.isfinite(end_pct)
                    and 0.0 <= start_pct <= 100.0
                    and 0.0 <= end_pct <= 100.0
                ):
                    continue
                ic_reference = str(
                    item.get("ic_reference", fallback.ic_reference)
                )
                ic_direction = str(
                    item.get("ic_direction", fallback.ic_direction)
                )
                if (
                    ic_reference not in allowed_references
                    or ic_direction not in allowed_directions
                ):
                    continue
                restored[key] = normalize_slope_range(
                    key,
                    SlopeRange(
                        start_pct,
                        end_pct,
                        ic_reference=ic_reference,
                        ic_direction=ic_direction,
                        preset_label=str(item.get("preset_label", "")),
                        selection_mode=selection_mode,
                    ),
                )
            except (KeyError, TypeError, ValueError):
                continue
        return restored

    def _save_slope_ranges(
        self,
        ranges: dict[str, SlopeRange],
    ) -> dict[str, SlopeRange]:
        defaults = default_slope_ranges()
        normalized = {
            key: normalize_slope_range(key, ranges.get(key, fallback))
            for key, fallback in defaults.items()
        }
        payload: dict[str, dict[str, object]] = {}
        for key, slope_range in normalized.items():
            if slope_range.is_auto_max:
                payload[key] = {"selection_mode": AUTO_MAX_SLOPE_MODE}
                continue
            payload[key] = {
                "start_pct": slope_range.start_pct,
                "end_pct": slope_range.end_pct,
                "ic_reference": slope_range.ic_reference,
                "ic_direction": slope_range.ic_direction,
                "preset_label": slope_range.preset_label,
                "selection_mode": PERCENTAGE_SLOPE_MODE,
            }
        settings = _app_settings()
        settings.setValue(
            SLOPE_RANGES_SETTINGS_KEY,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        )
        settings.sync()
        return normalized

    def _save_short_circuit_tsc_range(self, label: str) -> str:
        _start, _end, normalized = short_circuit_tsc_range_percentages(label)
        _app_settings().setValue(
            SHORT_CIRCUIT_TSC_RANGE_SETTINGS_KEY,
            normalized,
        )
        return normalized

    def _save_temperature_value(self, code: str, value: float) -> None:
        if code not in TEMP_CONDITION_DEFAULTS:
            return
        settings = _app_settings()
        settings.setValue(
            f"{TEMP_CONDITION_SETTINGS_PREFIX}{self._temperature_context}/{code}",
            float(value),
        )
        settings.sync()

    def _temperature_display_labels(self) -> dict[str, str]:
        return {
            code: _format_temperature_label(value)
            for code, value in self._temperature_values.items()
        }

    def _current_temperature_code(self) -> str:
        code = str(self.combo_temp.currentData() or "RT").strip().upper()
        return code if code in TEMP_CONDITION_DEFAULTS else "RT"

    @staticmethod
    def _report_condition_specs(
        mode_key: str,
    ) -> tuple[tuple[str, str, str], ...]:
        return (
            SHORT_REPORT_CONDITION_FIELDS
            if mode_key == "short"
            else DPT_REPORT_CONDITION_FIELDS
        )

    def _report_condition_mode_key(self) -> str:
        return (
            "short"
            if parse_test_mode(self.cfg.test_mode.mode) == TestMode.SHORT_CIRCUIT
            else "dpt"
        )

    def _save_current_report_conditions(self) -> None:
        if self._report_condition_context is None:
            return
        mode_key, bridge = self._report_condition_context
        settings = _app_settings()
        for (field, _label, _unit), edit in zip(
            self._report_condition_specs(mode_key),
            self._report_condition_edits,
        ):
            key = (
                f"{REPORT_CONDITION_SETTINGS_PREFIX}"
                f"{mode_key}/{bridge}/{field}"
            )
            value = edit.numeric_value()
            if value is None:
                settings.remove(key)
            else:
                settings.setValue(key, float(value))
        settings.sync()

    def _update_report_condition_edit_widths(self, _text: str = "") -> None:
        """Fit each condition editor to its text without growing the toolbar."""

        edits = self._report_condition_edits
        budget = int(self._report_condition_edit_width_budget)
        if not edits or budget <= 0:
            return

        minimum = max(1, int(self._report_condition_edit_min_width))
        required: list[int] = []
        for edit in edits:
            text = edit.text().strip()
            text_width = edit.fontMetrics().horizontalAdvance(text) if text else 0
            required.append(
                max(minimum, text_width + REPORT_CONDITION_EDIT_TEXT_PADDING)
            )

        if sum(required) <= budget:
            widths = required
        else:
            available_extra = max(0, budget - minimum * len(edits))
            needs = [max(0, width - minimum) for width in required]
            total_need = sum(needs)
            if total_need <= 0:
                widths = [minimum] * len(edits)
            else:
                scaled = [need * available_extra / total_need for need in needs]
                allocated = [min(need, int(value)) for need, value in zip(needs, scaled)]
                remainder = available_extra - sum(allocated)
                order = sorted(
                    range(len(edits)),
                    key=lambda index: scaled[index] - allocated[index],
                    reverse=True,
                )
                for index in order:
                    if remainder <= 0:
                        break
                    if allocated[index] >= needs[index]:
                        continue
                    allocated[index] += 1
                    remainder -= 1
                widths = [minimum + extra for extra in allocated]

        for edit, width in zip(edits, widths):
            edit.setFixedWidth(width)
        self.report_condition_group.updateGeometry()

    def _switch_report_condition_context(self) -> None:
        mode_key = self._report_condition_mode_key()
        bridge = str(self.combo_bridge.currentData() or "upper").lower()
        phase_code = self._current_report_phase_code()
        context = (mode_key, bridge)
        if context == self._report_condition_context:
            return
        self._save_current_report_conditions()
        settings = _app_settings()
        specs = self._report_condition_specs(mode_key)
        for index, ((field, label_text, unit_text), edit) in enumerate(
            zip(specs, self._report_condition_edits)
        ):
            self._report_condition_field_labels[index].setText(label_text)
            self._report_condition_unit_labels[index].setText(unit_text)
            key = (
                f"{REPORT_CONDITION_SETTINGS_PREFIX}"
                f"{mode_key}/{bridge}/{field}"
            )
            raw = settings.value(key, None)
            if raw is None:
                legacy_phase_codes = [
                    phase_code,
                    *(
                        f"{phase}{'H' if bridge == 'upper' else 'L'}"
                        for phase in PHASES
                        if f"{phase}{'H' if bridge == 'upper' else 'L'}"
                        != phase_code
                    ),
                ]
                for legacy_phase_code in legacy_phase_codes:
                    legacy_key = (
                        f"{REPORT_CONDITION_SETTINGS_PREFIX}"
                        f"{mode_key}/{legacy_phase_code}/{field}"
                    )
                    raw = settings.value(legacy_key, None)
                    if raw is not None:
                        break
            try:
                value = None if raw is None or str(raw).strip() == "" else float(raw)
            except (TypeError, ValueError):
                value = None
            edit.set_numeric_value(value)
        self._report_condition_context = context

    def _current_report_conditions(self) -> ReportConditions:
        self._switch_report_condition_context()
        mode_key = self._report_condition_mode_key()
        values = {
            field: edit.numeric_value()
            for (field, _label, _unit), edit in zip(
                self._report_condition_specs(mode_key),
                self._report_condition_edits,
            )
        }
        self._save_current_report_conditions()
        if mode_key == "short":
            return ShortReportConditions(**values)
        return DptReportConditions(**values)

    def _merge_recognized_report_conditions(
        self,
        conditions: ReportConditions,
        *,
        replace_missing: bool = False,
    ) -> None:
        """Merge a recognized condition snapshot into the current field edits.

        Two call patterns need opposite behaviour and both are legitimate:

        - ``replace_missing=False`` (default) enriches an active recognition.
          A field the new snapshot does not carry keeps whatever was already
          recognized for the same data set, so the Imax detected before the
          Vce/Cdesat scan is not erased by the later, narrower snapshot.
        - ``replace_missing=True`` loads a brand-new file. Any parameter the
          filename does not carry must be explicitly cleared: keeping the
          previous file's value or the QSettings history would make the
          report's column C write a condition that was never measured.
          ``set_numeric_value(None)`` goes through ``clear()``, and the
          following ``_save_current_report_conditions`` removes the matching
          QSettings keys so the next ``_switch_report_condition_context``
          cannot resurrect them.
        """
        self._switch_report_condition_context()
        mode_key = self._report_condition_mode_key()
        if mode_key == "short" and not isinstance(conditions, ShortReportConditions):
            return
        if mode_key == "dpt" and not isinstance(conditions, DptReportConditions):
            return
        for (field, _label, _unit), edit in zip(
            self._report_condition_specs(mode_key),
            self._report_condition_edits,
        ):
            value = getattr(conditions, field)
            if value is None and not replace_missing:
                continue
            edit.set_numeric_value(value)
        self._save_current_report_conditions()

    def _apply_detected_short_imax(self, result: ExtractResult | None) -> None:
        if (
            result is None
            or not result.short_circuit_mode
            or self._report_condition_mode_key() != "short"
            or result.is_metric_unavailable("短路过程", "短路电流Imax")
        ):
            return
        value = float(result.short_circuit.ic_max)
        if not math.isfinite(value):
            return
        self._merge_recognized_report_conditions(
            ShortReportConditions(imax_a=value)
        )

    def _place_report_condition_group(self, *, primary_row: bool) -> None:
        if primary_row == self._report_condition_in_primary_row:
            return
        if primary_row:
            self._toolbar_report_condition_row.removeWidget(
                self.report_condition_group
            )
            insert_at = self._toolbar_primary_row.indexOf(self.lbl_map_status) + 1
            self._toolbar_primary_row.insertWidget(
                insert_at,
                self.report_condition_group,
                1,
            )
        else:
            self._toolbar_primary_row.removeWidget(self.report_condition_group)
            self._toolbar_report_condition_row.addWidget(
                self.report_condition_group,
                1,
            )
        self._report_condition_in_primary_row = primary_row

    def _current_report_phase_code(self) -> str:
        phase = str(self.combo_phase.currentData() or "U").strip().upper()
        bridge = str(self.combo_bridge.currentData() or "upper").strip().lower()
        suffix = "L" if bridge == "lower" else "H"
        code = f"{phase}{suffix}"
        valid = {f"{item}{side}" for item in PHASES for side in ("H", "L")}
        if code in valid:
            return code
        fallback = str(self.profile.code or "UH").strip().upper()
        return fallback if fallback in valid else "UH"

    def _show_first_run_license_notice(self) -> None:
        app = QApplication.instance()
        if app is not None and app.platformName().lower() == "offscreen":
            return
        if not self._should_show_license_notice():
            return
        self._mark_license_notice_shown()
        self._show_license_notice(blocking=False)

    def _show_license_notice(self, *, blocking: bool = True) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(NONCOMMERCIAL_NOTICE_TITLE)
        dlg.setModal(True)
        dlg.setMinimumWidth(820)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)

        poster = QPixmap(str(commercial_notice_poster_path()))
        if not poster.isNull():
            poster_label = QLabel()
            poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            poster_label.setPixmap(
                poster.scaledToWidth(
                    780,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            poster_label.setStyleSheet(
                "background:#07111d;border:1px solid #28bce8;border-radius:8px;"
            )
            layout.addWidget(poster_label)
        else:
            title = QLabel(NONCOMMERCIAL_NOTICE_TITLE)
            title.setStyleSheet("font-size:18px;font-weight:700;color:#f9e2af;")
            layout.addWidget(title)

            body = QLabel(commercial_authorization_message())
            body.setWordWrap(True)
            body.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            body.setStyleSheet("line-height:1.35;color:#f5f5f5;")
            layout.addWidget(body)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "font-family:Arial;font-size:13px;min-width:64px;"
        )
        buttons.accepted.connect(dlg.accept)
        layout.addWidget(buttons)
        if blocking:
            dlg.exec()
        else:
            dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self._license_notice_dialog = dlg
            dlg.finished.connect(
                lambda _result: setattr(self, "_license_notice_dialog", None)
            )
            dlg.open()

    def _build_context_menu_selector(self) -> QWidget:
        box = QFrame()
        box.setObjectName("contextMenuSelector")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(4)

        label = QLabel("功能菜单")
        label.setObjectName("contextMenuSelectorLabel")
        self._context_menu_label = label
        label.setVisible(False)

        self._context_menu_buttons: list[QPushButton] = []
        for text, key in (
            ("光标", "cursor"),
            ("缩放", "zoom"),
        ):
            btn = QPushButton(text)
            btn.setObjectName("contextMenuSelectorButton")
            btn.setCheckable(True)
            if key == "cursor":
                btn.setChecked(self.wave_plot.cursor_switch_enabled())
                btn.clicked.connect(
                    lambda checked=False: self.wave_plot.set_cursor_switch_enabled(
                        checked
                    )
                )
                self.wave_plot.cursorVisibilityChanged.connect(
                    lambda enabled, button=btn: self._set_toolbar_button_checked(
                        button, enabled
                    )
                )
            else:
                btn.setChecked(self.wave_plot.selection_zoom_switch_enabled())
                btn.clicked.connect(
                    lambda checked=False: self.wave_plot.set_selection_zoom_switch_enabled(
                        checked
                    )
                )
                self.wave_plot.selectionZoomChanged.connect(
                    lambda enabled, button=btn: self._set_toolbar_button_checked(
                        button, enabled
                    )
                )
            lay.addWidget(btn)
            self._context_menu_buttons.append(btn)
        return box

    @staticmethod
    def _set_toolbar_button_checked(button: QPushButton, checked: bool) -> None:
        button.blockSignals(True)
        try:
            button.setChecked(bool(checked))
        finally:
            button.blockSignals(False)

    def _build_parameter_calc_group(self) -> QWidget:
        box = QFrame()
        box.setObjectName("paramCalcGroup")
        box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(box)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title = QLabel("参数计算")
        title.setObjectName("paramCalcTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_param_calc_title = title
        for widget in (
            title,
            self.lbl_pulse_count,
            self.lbl_off_pulse,
            self.spin_off_pulse,
            self.lbl_on_pulse,
            self.spin_on_pulse,
        ):
            lay.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return box

    def _build_test_mode_group(self) -> QWidget:
        box = QFrame()
        box.setObjectName("testModeGroup")
        box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(box)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        for widget in (self.lbl_test_mode, self.combo_test_mode):
            lay.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return box

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_toolbar_density(event.size().width())
        self._sync_splitter_sizes()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._save_current_report_conditions()
        self._save_current_setup_selection()
        self.shutdown_background_work()
        if self._license_notice_timer.isActive():
            self._license_notice_timer.stop()
        if self._license_notice_dialog is not None:
            self._license_notice_dialog.close()
            self._license_notice_dialog = None
        super().closeEvent(event)

    def shutdown_background_work(self) -> None:
        """Finish app-owned workers before the window is allowed to disappear."""

        if self._background_shutdown_complete:
            return
        self.statusBar().showMessage("正在安全关闭后台任务...")
        self.statusBar().repaint()
        self.report_progress._timer.stop()
        self.stop_api_server()

        # Invalidate queued callbacks, discard work that has not started, and
        # terminate the only external subprocess family before waiting for the
        # already-running in-process jobs to finish safely.  Waiting here keeps
        # the window visible until cleanup is complete, so there is no hidden
        # Python process continuing to consume CPU after the GUI has closed.
        self._load_request_id += 1
        self._scope_sync_request_id += 1
        self._report_request_id += 1
        self._load_pool.clear()
        self._scope_io_pool.clear()
        shutdown_tektronix_backend()
        self._scope_io_pool.waitForDone(-1)
        self._load_pool.waitForDone(-1)

        self._load_tasks.clear()
        self._scope_sync_tasks.clear()
        self._report_prepare_tasks.clear()
        self._report_tasks.clear()
        self._background_shutdown_complete = True

    def _apply_toolbar_density(self, window_width: int) -> None:
        """Keep the top controls legible without letting them overrun small screens."""
        if not hasattr(self, "toolbar"):
            return
        if window_width < 900:
            bucket = "tiny"
            font_px = 10
            label_px = 10
            min_h = 22
            pad_v = 1
            pad_h = 6
            spacing = 3
            test_w = 96
            context_min_w = 38
            context_pad_h = 5
            file_w = 260
            phase_w = 64
            bridge_w = 68
            temp_w = 0
            temp_value_w = 0
            pulse_w = 70
            show_temp = False
            show_context_label = False
            show_map_status = False
            text_mode = "tiny"
        elif window_width < 1180:
            bucket = "compact"
            font_px = 11
            label_px = 11
            min_h = 24
            pad_v = 1
            pad_h = 7
            spacing = 4
            test_w = 104
            context_min_w = 44
            context_pad_h = 7
            file_w = 360
            phase_w = 68
            bridge_w = 72
            temp_w = 0
            temp_value_w = 0
            pulse_w = 82
            show_temp = False
            show_context_label = False
            show_map_status = False
            text_mode = "compact"
        elif window_width < 1500:
            bucket = "medium"
            font_px = 12
            label_px = 12
            min_h = 25
            pad_v = 1
            pad_h = 9
            spacing = 4
            test_w = 108
            context_min_w = 48
            context_pad_h = 8
            file_w = 520
            phase_w = 72
            bridge_w = 78
            temp_w = 64
            temp_value_w = 70
            pulse_w = 92
            show_temp = True
            show_context_label = True
            show_map_status = True
            text_mode = "medium"
        else:
            bucket = "full"
            font_px = 13
            label_px = 12
            min_h = 26
            pad_v = 1
            pad_h = 11
            spacing = 5
            test_w = 112
            context_min_w = 52
            context_pad_h = 10
            file_w = 760
            phase_w = 78
            bridge_w = 84
            temp_w = 68
            temp_value_w = 72
            pulse_w = 96
            show_temp = True
            show_context_label = True
            show_map_status = True
            text_mode = "full"

        report_conditions_in_primary_row = bucket == "full"
        self._place_report_condition_group(
            primary_row=report_conditions_in_primary_row
        )

        control_h = min_h + 8
        param_control_h = max(22, min_h + 2)
        param_group_h = param_control_h + 8
        title_h = max(24, control_h - 4)
        group_h = control_h + 4
        test_mode_title_w = (
            64 if text_mode == "tiny" else 70 if text_mode == "compact" else 76
        )
        test_mode_group_w = test_mode_title_w + test_w + 12
        param_badge_min_w = 42 if text_mode in {"tiny", "compact"} else 46
        param_pulse_w = max(62, pulse_w - 18)
        param_pulse_min_h = max(18, param_control_h - 2)

        if self._toolbar_text_mode != text_mode:
            if text_mode == "tiny":
                self.btn_scope.setText("示波器")
                self.btn_open.setText("TSS")
                self.btn_recalc.setText("重算")
                self.btn_export.setText("导出")
                self.btn_select_report_template.setText("模板")
                self.btn_select_report_output.setText("位置")
                self.btn_write_report.setText("写入")
            elif text_mode == "compact":
                self.btn_scope.setText("示波器")
                self.btn_open.setText("打开 TSS")
                self.btn_recalc.setText("重算")
                self.btn_export.setText("导出")
                self.btn_select_report_template.setText("模板")
                self.btn_select_report_output.setText("位置")
                self.btn_write_report.setText("写报告")
            elif text_mode == "medium":
                self.btn_scope.setText("读取示波器")
                self.btn_open.setText("打开 TSS")
                self.btn_recalc.setText("重新计算")
                self.btn_export.setText("导出 Excel")
                self.btn_select_report_template.setText("加载模板")
                self.btn_select_report_output.setText("报告位置")
                self.btn_write_report.setText("写入报告")
            else:
                self.btn_scope.setText("读取示波器")
                self.btn_open.setText("打开 TSS")
                self.btn_recalc.setText("重新计算")
                self.btn_export.setText("导出 Excel")
                self.btn_select_report_template.setText("加载模板")
                self.btn_select_report_output.setText("报告位置")
                self.btn_write_report.setText("写入报告")
            short_menu = text_mode in {"tiny", "compact"}
            menu_labels = (
                ("光", "缩")
                if short_menu
                else ("光标", "缩放")
            )
            for btn, label in zip(self._context_menu_buttons, menu_labels):
                btn.setText(label)
            self._toolbar_text_mode = text_mode

        if self._toolbar_density_bucket == bucket:
            return
        self._toolbar_density_bucket = bucket

        for row in self._toolbar_rows + self._toolbar_tool_sections:
            row.setSpacing(spacing)
            row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.lbl_current_file.setMaximumWidth(file_w)
        self.lbl_current_file.setMinimumWidth(min(file_w, 220))
        self.lbl_current_file.setFixedHeight(title_h)
        self.lbl_top_status.setMinimumWidth(120)
        self.lbl_top_status.setFixedHeight(title_h)
        self.report_progress.setMinimumWidth(250 if window_width < 1180 else 360)
        self.report_progress.setMaximumWidth(520 if window_width < 1500 else 760)
        self.report_progress.setFixedHeight(title_h)
        self.combo_phase.setFixedWidth(phase_w)
        self.combo_bridge.setFixedWidth(bridge_w)
        self.report_condition_group.setFixedHeight(control_h)
        condition_edit_w = (
            50
            if report_conditions_in_primary_row
            else 64
            if window_width >= 1180
            else 54
        )
        self._report_condition_edit_width_budget = (
            condition_edit_w * len(self._report_condition_edits)
            + (4 if self._report_condition_edits else 0)
        )
        self._report_condition_edit_min_width = min(
            condition_edit_w,
            REPORT_CONDITION_EDIT_MIN_WIDTH,
        )
        condition_layout = self.report_condition_group.layout()
        if condition_layout is not None:
            condition_layout.setSpacing(2 if window_width < 1180 else 3)
        for edit in self._report_condition_edits:
            edit.setFixedHeight(max(20, control_h - 6))
        for label in (
            self.lbl_report_conditions,
            *self._report_condition_field_labels,
            *self._report_condition_unit_labels,
        ):
            label.setFixedHeight(max(20, control_h - 4))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_off_pulse.setFixedWidth(param_pulse_w)
        self.spin_on_pulse.setFixedWidth(param_pulse_w)
        for w in (
            self.btn_scope,
            self.btn_open,
            self.btn_recalc,
            self.btn_export,
            self.btn_select_report_template,
            self.btn_select_report_output,
            self.btn_write_report,
            self.combo_phase,
            self.combo_bridge,
            self.spin_temp_value,
        ):
            w.setFixedHeight(control_h)
        for label in (
            self.lbl_phase,
            self.lbl_bridge,
            self.lbl_temp,
            self.lbl_test_mode,
            self.lbl_pulse_count,
            self.lbl_off_pulse,
            self.lbl_on_pulse,
        ):
            label.setMinimumHeight(control_h)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.context_menu_selector.setFixedHeight(group_h)
        self.param_calc_group.setFixedHeight(param_group_h)
        for widget in (
            self.lbl_param_calc_title,
            self.lbl_pulse_count,
            self.lbl_off_pulse,
            self.lbl_on_pulse,
            self.spin_off_pulse,
            self.spin_on_pulse,
        ):
            widget.setFixedHeight(param_control_h)
            widget.setSizePolicy(
                QSizePolicy.Policy.Fixed,
                QSizePolicy.Policy.Fixed,
            )
        self.test_mode_group.setFixedSize(test_mode_group_w, param_group_h)
        self.lbl_test_mode.setFixedWidth(test_mode_title_w)
        self.combo_test_mode.setFixedWidth(test_w)
        for widget in (self.lbl_test_mode, self.combo_test_mode):
            widget.setFixedHeight(param_control_h)
            widget.setSizePolicy(
                QSizePolicy.Policy.Fixed,
                QSizePolicy.Policy.Fixed,
            )
        self.lbl_param_calc_title.setVisible(text_mode != "tiny")
        self.lbl_temp.setVisible(show_temp)
        self.combo_temp.setVisible(show_temp)
        self.spin_temp_value.setVisible(show_temp)
        if show_temp:
            self.combo_temp.setFixedWidth(temp_w)
            self.combo_temp.setFixedHeight(control_h)
            self.spin_temp_value.setFixedWidth(temp_value_w)
        self.lbl_map_status.setVisible(show_map_status)
        self._context_menu_label.setVisible(False)

        self.toolbar.setStyleSheet(
            f"""
            QFrame#toolbar {{
                background-color: #071113;
                border: 2px solid #28464c;
                border-radius: 8px;
            }}
            QFrame#toolbar QLabel {{
                background: transparent;
                font-size: {label_px}px;
            }}
            QFrame#toolbar QLabel#appTitle {{
                color: #f2f7f1;
                background: transparent;
                font-size: {font_px + 4}px;
                font-weight: 800;
                padding: 2px 8px;
            }}
            QFrame#toolbar QLabel#currentFileTitle {{
                color: #edf6ee;
                background: #0b1719;
                border: 1px solid #33545b;
                border-radius: 6px;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: {font_px + 3}px;
                font-weight: 800;
                padding: 3px 10px;
            }}
            QFrame#toolbar QLabel#topStatusInfo {{
                color: #aebcc3;
                background: #10151d;
                border: 1px solid #2d3b4b;
                border-radius: 6px;
                font-family: "Cascadia Mono", Consolas, "Microsoft YaHei UI", monospace;
                font-size: {label_px}px;
                padding: 3px 10px;
            }}
            QFrame#toolbar QPushButton {{
                background-color: #243036;
                color: #e4ecea;
                border: 1px solid #385057;
                border-radius: 6px;
                font-size: {font_px}px;
                padding: 0 {pad_h}px;
                min-height: {min_h}px;
                text-align: center;
            }}
            QFrame#toolbar QPushButton:hover {{
                background-color: #2e4148;
                border-color: #4c727a;
            }}
            QFrame#toolbar QPushButton#primaryButton {{
                background-color: #24c3d9;
                border-color: #5ee6f4;
                color: #061014;
                font-weight: 800;
            }}
            QFrame#toolbar QPushButton#accentButton {{
                background-color: #f4b64b;
                border-color: #f6d36b;
                color: #12100a;
                font-weight: 800;
            }}
            QFrame#toolbar QComboBox,
            QFrame#toolbar QSpinBox,
            QFrame#toolbar QDoubleSpinBox {{
                background-color: #102225;
                color: #e5efec;
                border: 1px solid #3d5960;
                border-radius: 6px;
                font-size: {font_px}px;
                padding: 0 {max(5, pad_h - 2)}px;
                min-height: {min_h}px;
            }}
            QFrame#toolbar QComboBox QAbstractItemView {{
                background-color: #081719;
                color: #edf6ee;
                selection-background-color: #28bce8;
                selection-color: #061014;
                border: 1px solid #5a8b93;
                outline: 0;
            }}
            QFrame#toolbar QComboBox QAbstractItemView::item {{
                color: #edf6ee;
                min-height: 26px;
                padding: 5px 9px;
            }}
            QFrame#toolbar QComboBox#tempSelector {{
                border-color: #315b5f;
                font-weight: 700;
            }}
            QFrame#toolbar QDoubleSpinBox#tempValue {{
                background-color: #172018;
                color: #f2d45c;
                border: 1px solid #6b5b23;
                border-radius: 6px;
                font-size: {font_px}px;
                font-weight: 800;
                padding: 0 {max(5, pad_h - 4)}px;
                min-height: {min_h}px;
            }}
            QFrame#toolbar QFrame#reportConditions {{
                background:#0c1719;
                border:1px solid #31545a;
                border-radius:7px;
            }}
            QFrame#toolbar QLabel#reportConditionsTitle {{
                color:#70dfeb;
                font-weight:800;
                padding-right:2px;
            }}
            QFrame#toolbar QLabel#reportConditionLabel {{
                color:#d9e5e2;
                font-size:{label_px}px;
            }}
            QFrame#toolbar QLabel#reportConditionUnit {{
                color:#8fa7aa;
                font-size:{label_px}px;
            }}
            QFrame#toolbar QLineEdit#reportConditionValue {{
                background:#101e20;
                color:#f2d45c;
                border:1px solid #3c6268;
                border-radius:5px;
                font-family:"Cascadia Mono", Consolas, monospace;
                font-size:{font_px}px;
                font-weight:700;
                padding:0 3px;
            }}
            QFrame#toolbar QLineEdit#reportConditionValue:focus {{
                border-color:#44d8e8;
                background:#13282b;
            }}
            QFrame#toolbar QFrame#paramCalcGroup {{
                background:#0c1515;
                border:1px solid #5d5128;
                border-radius:10px;
            }}
            QFrame#toolbar QFrame#testModeGroup {{
                background:#0c1515;
                border:1px solid #5d5128;
                border-radius:10px;
            }}
            QFrame#toolbar QLabel#paramCalcTitle {{
                background:#143338;
                color:#48d5e6;
                border:1px solid #2c6870;
                border-radius:7px;
                font-weight:800;
                font-size:{label_px}px;
                padding:0 {max(6, pad_h - 2)}px;
            }}
            QFrame#toolbar QLabel#testModeTitle {{
                background:#143338;
                color:#d8e4e1;
                border:1px solid #2c6870;
                border-radius:7px;
                font-weight:800;
                font-size:{label_px}px;
                padding:0 {max(6, pad_h - 2)}px;
            }}
            QFrame#toolbar QLabel#pulseCount {{
                color:#9ca9a6;
                font-size:{label_px}px;
                padding:0 1px;
            }}
            QFrame#toolbar QLabel#calcBadge {{
                background:#f0c54d;
                color:#16140b;
                border:1px solid #f7d56a;
                border-radius:7px;
                font-weight:800;
                font-size:{label_px}px;
                padding:0 {max(6, pad_h - 2)}px;
                min-width:{param_badge_min_w}px;
            }}
            QFrame#toolbar QFrame#paramCalcGroup QComboBox#pulseSelector {{
                background:#071113;
                color:#e9f2ef;
                border:1px solid #6a6140;
                border-radius:8px;
                font-size:{font_px}px;
                padding:0 {max(5, pad_h - 3)}px;
                min-height:{param_pulse_min_h}px;
                max-height:{param_control_h}px;
            }}
            QFrame#toolbar QFrame#testModeGroup QComboBox#testModeSelector {{
                background:#071113;
                color:#e9f2ef;
                border:1px solid #6a6140;
                border-radius:8px;
                font-size:{font_px}px;
                padding:0 {max(5, pad_h - 3)}px;
                min-height:{param_pulse_min_h}px;
                max-height:{param_control_h}px;
            }}
            QFrame#toolbar QFrame#reportProgressPanel {{
                background-color:#061314;
                border:1px solid #214a50;
                border-radius:8px;
            }}
            QFrame#toolbar QLabel#reportProgressStage {{
                color:#dff8f0;
                font-size:{label_px}px;
                font-weight:800;
            }}
            QFrame#toolbar QLabel#reportProgressDetail {{
                color:#89989d;
                font-size:{label_px}px;
                font-weight:700;
            }}
            QFrame#toolbar QLabel#reportProgressSeparator {{
                color:#284249;
                font-size:{label_px}px;
                font-weight:700;
            }}
            QFrame#toolbar QLabel#reportProgressPercent {{
                color:#bff9ef;
                font-family:"Cascadia Mono", Consolas, monospace;
                font-size:{label_px}px;
                font-weight:900;
            }}
            QFrame#toolbar QLabel#reportProgressEta {{
                color:#a8b7b8;
                font-family:"Cascadia Mono", Consolas, monospace;
                font-size:{max(10, label_px - 1)}px;
                font-weight:800;
            }}
            QFrame#toolbar QProgressBar#reportProgressTrack {{
                background-color:#020a0b;
                border:1px solid #10272b;
                border-radius:3px;
                min-height:4px;
                max-height:4px;
            }}
            QFrame#toolbar QProgressBar#reportProgressTrack::chunk {{
                background-color:#35d8d0;
                border-radius:2px;
            }}
            """
        )
        self.context_menu_selector.setStyleSheet(
            "QFrame#contextMenuSelector{background:#0b1719;"
            "border:1px solid #2b464b;border-radius:8px;}"
            f"QLabel#contextMenuSelectorLabel{{color:#aeb6d8;font-size:{label_px}px;"
            "padding-left:6px;padding-right:2px;}"
            "QPushButton#contextMenuSelectorButton{background:#142428;"
            "color:#d8e4e1;border:1px solid #344d53;border-radius:7px;"
            f"padding:0 {context_pad_h}px;"
            f"min-height:{min_h}px;min-width:{context_min_w}px;}}"
            "QPushButton#contextMenuSelectorButton:hover{background:#1f363c;}"
            "QPushButton#contextMenuSelectorButton:checked{background:#28bce8;"
            "color:#061014;border-color:#63dff2;font-weight:800;}"
        )
        self._update_report_condition_edit_widths()

    def _set_temperature_code(self, code: str) -> None:
        code = code if code in TEMP_CONDITION_DEFAULTS else "RT"
        idx = self.combo_temp.findData(code)
        self.combo_temp.blockSignals(True)
        self.spin_temp_value.blockSignals(True)
        try:
            if idx >= 0:
                self.combo_temp.setCurrentIndex(idx)
            self.spin_temp_value.setValue(self._temperature_values[code])
        finally:
            self.combo_temp.blockSignals(False)
            self.spin_temp_value.blockSignals(False)
        self.result_table.set_temperature_labels(self._temperature_display_labels())

    def _on_temperature_changed(self, _index: int = 0) -> None:
        code = str(self.combo_temp.currentData() or "RT")
        code = code if code in TEMP_CONDITION_DEFAULTS else "RT"
        self.spin_temp_value.blockSignals(True)
        try:
            self.spin_temp_value.setValue(self._temperature_values[code])
        finally:
            self.spin_temp_value.blockSignals(False)
        self.result_table.set_temperature_labels(self._temperature_display_labels())
        self._save_current_setup_selection()
        if self.result is not None:
            self.result_table.set_result(self.result)

    def _on_temperature_value_changed(self, value: float) -> None:
        code = str(self.combo_temp.currentData() or "RT")
        if code not in TEMP_CONDITION_DEFAULTS:
            return
        self._temperature_values[code] = float(value)
        self._save_temperature_value(code, float(value))
        self.result_table.set_temperature_labels(self._temperature_display_labels())
        if self.result is not None:
            self.result_table.set_result(self.result)

    def _on_splitter_moved(self, _pos: int, _index: int) -> None:
        sizes = self.splitter.sizes()
        total = sum(sizes)
        if total > 0:
            self._split_ratio = sizes[0] / total
            self._splitter_user_moved = True

    def _sync_splitter_sizes(self) -> None:
        """波形区尽量大；参数表按内容紧凑宽度，避免拖动光标触发布局抖动。"""
        w = self.splitter.width()
        if w < 200:
            return
        handle = self.splitter.handleWidth()
        inner = max(1, w - handle)
        compact_right = self.result_table.preferred_panel_width()
        if self._splitter_user_moved:
            left = max(
                self.wave_plot.minimumWidth(),
                int(round(inner * self._split_ratio)),
            )
            right = max(self.result_table.minimumWidth(), inner - left)
        else:
            right = max(
                self.result_table.minimumWidth(),
                min(compact_right, int(inner * 0.34)),
            )
            left = max(self.wave_plot.minimumWidth(), inner - right)
        if left + right > inner:
            left = max(self.wave_plot.minimumWidth(), inner - right)
        self.result_table.setMaximumWidth(compact_right)
        self.splitter.setSizes([left, right])

    def _set_pulse_spin_values(self, off_pulse: int, on_pulse: int) -> None:
        self.spin_off_pulse.blockSignals(True)
        self.spin_on_pulse.blockSignals(True)
        try:
            self.spin_off_pulse.setValue(max(1, min(10, off_pulse)))
            self.spin_on_pulse.setValue(max(1, min(10, on_pulse)))
        finally:
            self.spin_off_pulse.blockSignals(False)
            self.spin_on_pulse.blockSignals(False)

    def _update_pulse_toolbar(self, detected_count: int, off_pulse: int, on_pulse: int) -> None:
        mx = max(1, min(10, detected_count)) if detected_count > 0 else 10
        self.spin_off_pulse.blockSignals(True)
        self.spin_on_pulse.blockSignals(True)
        try:
            self.spin_off_pulse.setMaximum(mx)
            self.spin_on_pulse.setMaximum(mx)
            self.spin_off_pulse.setValue(max(1, min(mx, off_pulse)))
            self.spin_on_pulse.setValue(max(1, min(mx, on_pulse)))
            single = detected_count == 1
            self.spin_on_pulse.setEnabled(not single)
            self.lbl_on_pulse.setEnabled(not single)
            if detected_count > 0:
                suffix = "（单脉冲·仅关断）" if single else ""
                self.lbl_pulse_count.setText(f"共 {detected_count} 波{suffix}")
            else:
                self.lbl_pulse_count.setText("共 -- 波")
        finally:
            self.spin_off_pulse.blockSignals(False)
            self.spin_on_pulse.blockSignals(False)

    def _on_test_mode_changed(self, _index: int = 0) -> None:
        data = self.combo_test_mode.currentData()
        if data is not None:
            self.cfg.test_mode.mode = str(data)
        self._apply_test_mode_ui()
        self.profile = self._current_profile()
        if self.bundle is not None:
            self._recalculate(reset_manual=True)

    def _apply_test_mode_ui(self) -> None:
        mode = parse_test_mode(self.cfg.test_mode.mode)
        is_dpt = mode == TestMode.DPT
        is_offset = mode == TestMode.OFFSET_MEASUREMENT
        if is_offset:
            self._save_current_report_conditions()
        else:
            self._switch_report_condition_context()
        self.report_condition_group.setVisible(not is_offset)
        if not is_offset:
            self._restore_pre_offset_cursor_mode()
        for w in self._pulse_toolbar_widgets:
            w.setEnabled(is_dpt)
            w.setVisible(is_dpt)
        if is_offset:
            self.btn_export.setToolTip("偏移测量模式不生成参数 Excel")
            self.btn_export.setEnabled(False)
            self.btn_select_report_template.setEnabled(False)
            self.btn_select_report_output.setEnabled(False)
            self.btn_write_report.setEnabled(False)
        elif not is_dpt:
            self.btn_export.setToolTip("导出短路测试 Excel")
            self.btn_export.setEnabled(True)
            self.btn_select_report_template.setEnabled(True)
            self.btn_select_report_output.setEnabled(True)
            self.btn_write_report.setEnabled(True)
        else:
            self.btn_export.setToolTip("导出当前结果到 Excel")
            self.btn_export.setEnabled(True)
            self.btn_select_report_template.setEnabled(True)
            self.btn_select_report_output.setEnabled(True)
            self.btn_write_report.setEnabled(True)

    def _on_pulse_spin_changed(self, _value: int) -> None:
        if parse_test_mode(self.cfg.test_mode.mode) != TestMode.DPT:
            return
        self._on_pulse_selection_changed()

    def _apply_offset_cursor_mode_defaults(self) -> None:
        if self._pre_offset_cursor_type is None:
            self._pre_offset_cursor_type = self.wave_plot.cursor_type()
            self._pre_offset_cursor_linked = self.wave_plot.cursor_linked()
        self.wave_plot.set_cursor_type("waveform")

    def _restore_pre_offset_cursor_mode(self) -> None:
        if self._pre_offset_cursor_type is None:
            return
        cursor_type = self._pre_offset_cursor_type
        cursor_linked = self._pre_offset_cursor_linked
        self._pre_offset_cursor_type = None
        self._pre_offset_cursor_linked = None
        self.wave_plot.set_cursor_type(cursor_type)
        if cursor_linked is not None:
            self.wave_plot.set_cursor_linked(cursor_linked)

    def _save_offset_cursor_window(self, t_a_us: float, t_b_us: float) -> None:
        if self.bundle is None:
            return
        a_us, b_us = sorted((float(t_a_us), float(t_b_us)))
        self._offset_cursor_window_us = (a_us, b_us)
        self._offset_cursor_waveform_source = self.bundle.meta.source_path

    def _offset_cursor_window_for_current_waveform(
        self,
    ) -> tuple[float, float] | None:
        if (
            self.bundle is None
            or self._offset_cursor_window_us is None
            or self._offset_cursor_waveform_source != self.bundle.meta.source_path
        ):
            return None
        return self._offset_cursor_window_us

    def _sync_offset_cursor_window_from_plot(self) -> None:
        cursors = self.wave_plot.cursors_t_us()
        if cursors is not None:
            self._save_offset_cursor_window(cursors[0], cursors[1])

    def _restore_offset_cursor_window_to_plot(self) -> None:
        window = self._offset_cursor_window_for_current_waveform()
        if window is None:
            self._sync_offset_cursor_window_from_plot()
            return
        self.wave_plot.set_global_cursor_window(window[0], window[1])

    def _on_global_cursors_moved(self, t_a_us: float, t_b_us: float) -> None:
        """Global 模式 A/B 拖动：按物理光标位置更新 statusBar（A/B 与波形上一致）。"""
        dt_us = t_b_us - t_a_us
        freq_khz = 1.0e3 / abs(dt_us) if abs(dt_us) > 1e-12 else 0.0
        freq_disp = (
            f"{freq_khz / 1000:.2f} MHz"
            if freq_khz >= 1000
            else f"{freq_khz:.2f} kHz"
        )
        self.statusBar().showMessage(
            f"光标测量: A={t_a_us:.3f} µs  B={t_b_us:.3f} µs  "
            f"Δt={dt_us:+.3f} µs  |Δt|={abs(dt_us):.3f} µs  1/|Δt|={freq_disp}"
        )
        if parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT:
            self._save_offset_cursor_window(t_a_us, t_b_us)
            self._refresh_offset_measurement_table(update_auxiliary=True)

    def _on_horizontal_cursors_moved(self, ha: float, hb: float) -> None:
        if self._active_slope_param is not None:
            return
        if self._active_parameter_context_key == ("反向恢复", "Irr"):
            # Irr's recovered Base (Ha) is independently movable.  Persist it
            # only after WaveformPlot commits the horizontal move; mouse-move
            # remains label-only and never starts a peak/platform scan.
            self._touch_manual_waveform_source()
            self._manual_extreme_references[("反向恢复", "Irr")] = (
                float(ha),
                float(hb),
            )
        dy = hb - ha
        self.statusBar().showMessage(
            f"横光标: Ha={ha:+.3f}  Hb={hb:+.3f}  Δy={dy:+.3f}"
        )

    def _on_waveform_view_range_changed(self) -> None:
        if parse_test_mode(self.cfg.test_mode.mode) != TestMode.OFFSET_MEASUREMENT:
            return
        if any(range_key == "screen" for _source, _metric, range_key in self._offset_measurements):
            self._refresh_offset_measurement_table(update_auxiliary=True)

    def _current_profile(self) -> BridgeProfile:
        phase = self.combo_phase.currentData()
        bridge = self.combo_bridge.currentData()
        profile, custom = resolve_profile(
            phase,
            bridge,
            self._channel_store,
            source_path=self._current_mapping_source_path(),
        )
        mode = parse_test_mode(self.cfg.test_mode.mode)
        if not custom and self.bundle is not None:
            if mode == TestMode.SHORT_CIRCUIT:
                inferred = infer_short_circuit_mapping_from_bundle(self.bundle, bridge)
                if inferred is not None:
                    profile = apply_mapping(
                        as_short_circuit_profile(make_profile(phase, bridge)),
                        inferred,
                    )
                else:
                    profile = as_short_circuit_profile(profile)
            else:
                inferred, _source = infer_best_mapping_from_bundle(
                    self.bundle,
                    bridge,
                    prefer_labels=self.bundle.meta.source_kind == "scope",
                )
                if inferred is not None:
                    profile = apply_mapping(profile, inferred)
        else:
            profile = _profile_for_test_mode(profile, self.cfg)
        self._mapping_custom = custom
        self._update_map_status_label()
        return profile

    def _current_mapping_source_path(self) -> str:
        if self.bundle is not None and self.bundle.meta.source_path:
            return self.bundle.meta.source_path
        return self._current_path or ""

    def _update_map_status_label(self) -> None:
        if self._mapping_custom:
            self.lbl_map_status.setText("已自定义通道")
        else:
            self.lbl_map_status.setText("")

    def _on_pulse_selection_changed(self) -> None:
        if parse_test_mode(self.cfg.test_mode.mode) != TestMode.DPT:
            return
        off = int(self.spin_off_pulse.value())
        on = int(self.spin_on_pulse.value())
        if on < off:
            QMessageBox.warning(
                self,
                "脉冲选择无效",
                f"开通波次 ({on}) 不能早于关断波次 ({off})。",
            )
            self._set_pulse_spin_values(
                self.cfg.pulse_selection.off_pulse,
                self.cfg.pulse_selection.on_pulse,
            )
            return
        self.cfg.pulse_selection.off_pulse = off
        self.cfg.pulse_selection.on_pulse = on
        self._recalculate()

    def _on_phase_bridge_changed(self) -> None:
        self._switch_temperature_context()
        self._switch_report_condition_context()
        self._save_current_setup_selection()
        self.profile = self._current_profile()
        if self.bundle:
            # Changing phase/bridge selects a new test context.  It must not
            # behave like another click on the previously active parameter
            # row, otherwise the replot immediately enters that row's local
            # zoom again.
            self._recalculate(
                reset_manual=True,
                restore_active_metric_context=False,
            )

    def _on_apply_label_mapping_requested(self) -> None:
        if self.bundle is None:
            QMessageBox.information(
                self,
                "未加载 TSS",
                "请先加载 TSS 波形文件，再按标签识别通道。",
            )
            return
        phase = self.combo_phase.currentData()
        bridge = self.combo_bridge.currentData()
        mapping = infer_mapping_from_bundle(self.bundle, bridge)
        if mapping is None:
            QMessageBox.information(
                self,
                "无法识别",
                "当前 TSS 无有效通道标签，或标签无法匹配当前上/下桥配置。",
            )
            return
        errors = validate_mapping(mapping, self.bundle)
        if errors:
            QMessageBox.warning(
                self,
                "映射无效",
                "按标签识别得到的映射不可用：\n\n"
                + "\n".join(f"- {err}" for err in errors),
            )
            return
        self._channel_store.set(
            phase,
            bridge,
            mapping,
            source_path=self._current_mapping_source_path(),
        )
        self.profile = self._current_profile()
        self._mapping_custom = True
        self._update_map_status_label()
        self._recalculate(reset_manual=True)
        self.statusBar().showMessage("已按 TSS 标签识别并应用当前通道映射")

    def _on_waveform_channel_mapping_requested(self, source_key: str, logical_role: str) -> None:
        if self.bundle is None:
            return
        source_key = normalize_channel_reference(source_key)
        phase = self.combo_phase.currentData()
        bridge = self.combo_bridge.currentData()
        current = ChannelMapping.from_profile(self.profile)
        parts = {key: getattr(current, key) for key in LOGICAL_SIGNAL_KEYS}
        ic_sum = bool(current.ic_from_sum_irr_il)
        irr_diff = bool(current.irr_from_ic_minus_il)

        if logical_role:
            if logical_role not in LOGICAL_SIGNAL_KEYS:
                return
            previous_channel = str(parts.get(logical_role) or "")
            parts[logical_role] = source_key
            if logical_role == "ic":
                ic_sum = False
            elif logical_role == "irr":
                irr_diff = False
        else:
            for key in LOGICAL_SIGNAL_KEYS:
                if normalize_channel_reference(parts.get(key)) == source_key:
                    parts[key] = ""

        mapping = ChannelMapping(
            **parts,
            ic_from_sum_irr_il=ic_sum,
            irr_from_ic_minus_il=irr_diff,
        )
        if logical_role:
            mapping = resolve_mapping_conflicts(
                mapping,
                logical_role,
                previous_channel,
            )
        errors = validate_mapping(mapping, self.bundle, require_existing=False)
        if errors:
            QMessageBox.warning(
                self,
                "映射无效",
                "该设置会导致参数计算通道不完整或重复：\n\n"
                + "\n".join(f"- {err}" for err in errors),
            )
            return

        self._channel_store.set(
            phase,
            bridge,
            mapping,
            source_path=self._current_mapping_source_path(),
        )
        self.profile = self._current_profile()
        self._mapping_custom = True
        self._update_map_status_label()
        self._recalculate(reset_manual=True)
        role_label = logical_role or "未映射"
        self.statusBar().showMessage(f"{source_key} 已映射为 {role_label}")

    def _on_waveform_channel_label_changed(self, source_key: str, label: str) -> None:
        if self.bundle is None:
            return
        source_key = source_key.upper()
        if source_key not in self.bundle.channels:
            return
        label = label.strip()
        if label:
            self.bundle.meta.channel_labels[source_key] = label
            self.statusBar().showMessage(f"{source_key} 标签已改为 {label}")
        else:
            self.bundle.meta.channel_labels.pop(source_key, None)

    def _on_waveform_channel_unit_changed(self, source_key: str, unit: str) -> None:
        if self.bundle is None:
            return
        source_key = normalize_channel_reference(source_key)
        base = source_key[1:] if source_key.startswith("-") else source_key
        unit = str(unit or "").strip()
        if unit:
            self.bundle.meta.channel_unit_overrides[base] = unit
        else:
            self.bundle.meta.channel_unit_overrides.pop(base, None)
            self.statusBar().showMessage(f"{source_key} 标签已清空")
        if parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT:
            self._refresh_offset_measurement_table()

    def _on_waveform_channel_inversion_changed(
        self, source_key: str, enabled: bool
    ) -> None:
        if self.bundle is None:
            return
        source_key = normalize_channel_reference(source_key)
        base = source_key[1:] if source_key.startswith("-") else source_key
        if not base:
            return
        if enabled:
            self.bundle.meta.channel_display_inversions.add(base)
        else:
            self.bundle.meta.channel_display_inversions.discard(base)
        self._invalidate_manual_adjustments_for_channel_transform(base)
        if parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT:
            self._refresh_offset_measurement_table(update_auxiliary=True)
        else:
            self._recalculate(reset_manual=False)
        state = "反相" if enabled else "原始方向"
        self.statusBar().showMessage(f"{base} 已切换为{state}")

    def _set_profile_combos(self, profile: BridgeProfile) -> None:
        pi = self.combo_phase.findData(profile.phase)
        if pi >= 0:
            self.combo_phase.blockSignals(True)
            self.combo_phase.setCurrentIndex(pi)
            self.combo_phase.blockSignals(False)
        bi = self.combo_bridge.findData(profile.bridge)
        if bi >= 0:
            self.combo_bridge.blockSignals(True)
            self.combo_bridge.setCurrentIndex(bi)
            self.combo_bridge.blockSignals(False)
        self.profile, self._mapping_custom = resolve_profile(
            profile.phase,
            profile.bridge,
            self._channel_store,
            source_path=self._current_mapping_source_path(),
        )
        self.profile = _profile_for_test_mode(self.profile, self.cfg)
        self._switch_temperature_context()
        if parse_test_mode(self.cfg.test_mode.mode) != TestMode.OFFSET_MEASUREMENT:
            self._switch_report_condition_context()
        self._update_map_status_label()

    def _open_waveform(self) -> None:
        fallback = (
            Path(self._current_path).parent
            if self._current_path
            and (self.bundle is None or self.bundle.meta.source_kind == "file")
            else Path.home()
        )
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开波形文件",
            open_dialog_start_dir(fallback),
            "TSS 会话 (*.tss);;All (*)",
        )
        if path:
            self._load_file(path, background=True)

    def _read_scope_waveform(self) -> None:
        self._load_request_id += 1
        request_id = self._load_request_id
        profile_code = make_profile(
            str(self.combo_phase.currentData() or self.profile.phase),
            str(self.combo_bridge.currentData() or self.profile.bridge),
        ).code
        task = _ScopeLoadTask(
            request_id,
            self._load_cfg_for_new_file(),
            profile_code,
            make_profile(
                str(self.combo_phase.currentData() or self.profile.phase),
                str(self.combo_bridge.currentData() or self.profile.bridge),
            ),
        )
        task.signals.progress.connect(self._on_background_load_progress)
        task.signals.finished.connect(self._on_background_load_finished)
        task.signals.failed.connect(self._on_background_load_failed)
        self._load_tasks[request_id] = task
        self._set_load_busy(True, "USB 示波器")
        self._begin_task_progress("数据导入", TASK_PROGRESS_TOTAL, "正在连接 USB 示波器...")
        self._scope_io_pool.start(task)

    def _load_cfg_for_new_file(self) -> AppConfig:
        self._save_current_report_conditions()
        self._save_current_setup_selection()
        cfg = deepcopy(self.cfg)
        cfg.vdc_override = None
        cfg.slope_ranges = deepcopy(self._slope_ranges)
        cfg.short_circuit_tsc_range = self._load_short_circuit_tsc_range()
        return cfg

    def _set_load_busy(self, busy: bool, path: str = "") -> None:
        self.btn_scope.setEnabled(not busy)
        self.btn_open.setEnabled(not busy)
        self.btn_recalc.setEnabled(not busy)
        self.btn_export.setEnabled(not busy)
        self.btn_select_report_template.setEnabled(not busy)
        self.btn_select_report_output.setEnabled(not busy)
        self.btn_write_report.setEnabled(not busy)
        if busy:
            self.lbl_current_file.setText(f"正在加载 {Path(path).name}")
            self.lbl_current_file.setToolTip(path)
            self.statusBar().showMessage(f"正在后台加载: {Path(path).name}")
        else:
            self._apply_test_mode_ui()

    def _set_report_busy(self, busy: bool) -> None:
        busy = bool(busy)
        if busy != self._report_interaction_locked:
            if busy:
                controls: list[QWidget] = []
                seen: set[int] = set()
                for widget_type in (QPushButton, QComboBox, QDoubleSpinBox):
                    for widget in self.toolbar.findChildren(widget_type):
                        if id(widget) in seen:
                            continue
                        seen.add(id(widget))
                        controls.append(widget)
                self._report_toolbar_enabled_states = [
                    (widget, widget.isEnabled()) for widget in controls
                ]
                for widget, _enabled in self._report_toolbar_enabled_states:
                    widget.setEnabled(False)

                self._report_result_table_enabled = self.result_table.isEnabled()
                self.result_table.setEnabled(False)
                mouse_attribute = Qt.WidgetAttribute.WA_TransparentForMouseEvents
                self._report_waveform_mouse_transparent = self.wave_plot.testAttribute(
                    mouse_attribute
                )
                self._report_splitter_mouse_transparent = self.splitter.testAttribute(
                    mouse_attribute
                )
                self.wave_plot.setAttribute(mouse_attribute, True)
                self.splitter.setAttribute(mouse_attribute, True)

                focus_widgets = [
                    self.wave_plot,
                    *self.wave_plot.findChildren(QWidget),
                ]
                self._report_focus_policies = [
                    (widget, widget.focusPolicy())
                    for widget in focus_widgets
                    if widget.focusPolicy() != Qt.FocusPolicy.NoFocus
                ]
                for widget, _policy in self._report_focus_policies:
                    widget.clearFocus()
                    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                focus_widget = QApplication.focusWidget()
                if focus_widget is not None:
                    focus_widget.clearFocus()
            else:
                for widget, enabled in self._report_toolbar_enabled_states:
                    widget.setEnabled(enabled)
                self._report_toolbar_enabled_states = []
                self.result_table.setEnabled(self._report_result_table_enabled)
                mouse_attribute = Qt.WidgetAttribute.WA_TransparentForMouseEvents
                self.wave_plot.setAttribute(
                    mouse_attribute,
                    self._report_waveform_mouse_transparent,
                )
                self.splitter.setAttribute(
                    mouse_attribute,
                    self._report_splitter_mouse_transparent,
                )
                for widget, policy in self._report_focus_policies:
                    # Report capture temporarily swaps/restores the waveform
                    # page.  PyQtGraph may destroy child controls during that
                    # rebuild while their Python wrappers remain in this
                    # snapshot; calling a QWidget method on such a wrapper
                    # raises ``wrapped C/C++ object ... has been deleted`` and
                    # used to abort the whole report-completion handler.
                    if not sip.isdeleted(widget):
                        widget.setFocusPolicy(policy)
                self._report_focus_policies = []
            self._report_interaction_locked = busy
        if busy:
            self.statusBar().showMessage("正在处理报告...")

    def _alert(self, level: str, title: str, message: str) -> None:
        """统一的通知出口。

        API 自动化期间（``_api_silent > 0``）绝不弹模态框——模态会阻塞
        Qt 主线程事件循环，使后续 RPC 永远拿不到回执。改为写状态栏并把
        文案留在工具提示里，调用方通过 RPC 返回值获知结果。
        """
        text = f"{title}：{message}" if message else title
        if self._api_silent > 0:
            self.statusBar().showMessage(text, 10000)
            self.lbl_top_status.setToolTip(text)
            return
        if level == "info":
            QMessageBox.information(self, title, message)
        elif level == "warning":
            QMessageBox.warning(self, title, message)
        else:
            QMessageBox.critical(self, title, message)

    def _try_begin_report_operation(self) -> bool:
        if self._report_operation_active:
            return False
        self._report_operation_active = True
        self._set_report_busy(True)
        return True

    def _release_report_operation(self) -> None:
        self._report_operation_active = False
        self._set_report_busy(False)

    def _begin_task_progress(self, stage: str, total: int, label: str) -> bool:
        total = max(1, int(total))
        if self._task_progress_owner == stage and self.report_progress.is_running():
            # A report can pass through template, preparation and capture entry
            # points.  Re-entering the same task must never reset visible
            # progress or its ETA history.
            self._report_progress_active = True
            return False
        self._task_progress_owner = stage
        self._report_progress_active = True
        self.report_progress.begin(total, label, stage=stage)
        return True

    def _set_task_progress(
        self,
        value: int,
        total: int,
        label: str,
        *,
        stage: str | None = None,
        eta_phase: str | None = None,
        eta_completed: int = 0,
        eta_total: int = 0,
    ) -> None:
        if stage is not None and stage != self._task_progress_owner:
            return
        total = max(1, int(total))
        self.report_progress.update_progress(
            value,
            total,
            label,
            stage=stage,
            eta_phase=eta_phase,
            eta_completed=eta_completed,
            eta_total=eta_total,
        )

    def _set_task_progress_busy(
        self,
        label: str,
        *,
        stage: str | None = None,
        value: int | None = None,
        total: int | None = None,
    ) -> None:
        if stage is not None and stage != self._task_progress_owner:
            return
        if value is None:
            self.report_progress.set_busy(label, stage=stage)
            return
        self.report_progress.update_busy_progress(
            value,
            max(1, int(total if total is not None else self.report_progress.maximum())),
            label,
            stage=stage,
        )

    def _finish_task_progress(
        self,
        label: str,
        *,
        ok: bool,
        stage: str | None = None,
    ) -> None:
        if stage is not None and stage != self._task_progress_owner:
            return
        self.report_progress.finish(label, ok=ok, stage=stage)
        self._report_progress_active = False
        self._task_progress_owner = None

    def _begin_report_progress(
        self,
        total: int,
        label: str,
        *,
        timing_stage: str | None = None,
    ) -> None:
        started = self._begin_task_progress("报告写入", total, label)
        if not started:
            return
        if self._active_report_timing_context is not None and timing_stage is not None:
            budgets = self._report_timing_history.estimate(
                self._active_report_timing_context
            )
            self.report_progress.begin_report_timing(
                budgets,
                report_timing_stage_windows(budgets),
                timing_stage,
            )

    def _estimate_report_result_count(self) -> int:
        result = self.result
        if (
            result is None
            or result.short_circuit_mode
            or result.single_pulse_mode
            or int(result.detected_pulse_count or 0) <= 2
        ):
            return 1
        return max(
            1,
            len(
                dpt_export_pulse_pairs(
                    int(result.detected_pulse_count),
                    include_pair=(
                        int(result.off_pulse_index),
                        int(result.on_pulse_index),
                    ),
                )
            ),
        )

    def _initialize_report_timing(
        self,
        *,
        existing_report: bool,
        report_path: Path,
    ) -> None:
        if self._active_report_timing_context is not None:
            return
        size_path = report_path
        if not existing_report:
            template = self._current_report_template_source()
            if template is not None:
                size_path = template
        try:
            size_bytes = max(0, int(size_path.stat().st_size))
        except OSError:
            size_bytes = 0
        self._active_report_timing_context = ReportTimingContext(
            existing_report=bool(existing_report),
            report_size_bytes=size_bytes,
            image_count=len(self._report_image_params()),
            result_count=self._estimate_report_result_count(),
            first_in_session=self._report_writes_this_session == 0,
        )

    def _set_report_progress(
        self,
        value: int,
        total: int,
        label: str,
        *,
        eta_phase: str | None = None,
        eta_completed: int = 0,
        eta_total: int = 0,
        timing_stage: str | None = None,
        timing_completed: int = 0,
        timing_total: int = 0,
    ) -> None:
        if timing_stage is not None:
            self.report_progress.observe_report_timing(
                timing_stage,
                timing_completed,
                timing_total,
            )
        self._set_task_progress(
            value,
            total,
            label,
            stage="报告写入",
            eta_phase=eta_phase,
            eta_completed=eta_completed,
            eta_total=eta_total,
        )

    def _set_report_progress_busy(
        self,
        label: str,
        *,
        value: int | None = None,
        total: int | None = None,
        timing_stage: str | None = None,
    ) -> None:
        if timing_stage is not None:
            self.report_progress.observe_report_timing(timing_stage)
        self._set_task_progress_busy(
            label,
            stage="报告写入",
            value=value,
            total=total,
        )

    def _finish_report_progress(self, label: str, *, ok: bool) -> None:
        durations = self.report_progress.finish_report_timing()
        context = self._active_report_timing_context
        self._active_report_timing_context = None
        if ok and context is not None and durations:
            self._report_timing_history.record(context, durations)
            _app_settings().setValue(
                REPORT_TIMING_SETTINGS_KEY,
                self._report_timing_history.to_json(),
            )
            self._report_writes_this_session += 1
        self._finish_task_progress(label, ok=ok, stage="报告写入")

    def _start_background_load(self, path: str) -> None:
        self._load_request_id += 1
        request_id = self._load_request_id
        cfg = self._load_cfg_for_new_file()
        task = _WaveformLoadTask(
            request_id,
            path,
            cfg,
            make_profile(
                str(self.combo_phase.currentData() or self.profile.phase),
                str(self.combo_bridge.currentData() or self.profile.bridge),
            ),
        )
        task.signals.progress.connect(self._on_background_load_progress)
        task.signals.finished.connect(self._on_background_load_finished)
        task.signals.failed.connect(self._on_background_load_failed)
        self._load_tasks[request_id] = task
        self._set_load_busy(True, path)
        self._begin_task_progress("数据导入", TASK_PROGRESS_TOTAL, "准备读取原始数据...")
        self._load_pool.start(task)

    def _on_background_load_progress(
        self,
        request_id: int,
        value: int,
        total: int,
        label: str,
        eta_phase: str = "",
        eta_completed: int = 0,
        eta_total: int = 0,
    ) -> None:
        if request_id != self._load_request_id:
            return
        self._set_task_progress(
            value,
            total,
            label,
            stage="数据导入",
            eta_phase=eta_phase or None,
            eta_completed=eta_completed,
            eta_total=eta_total,
        )

    def _on_background_load_finished(
        self,
        request_id: int,
        outcome: _WaveformLoadOutcome,
    ) -> None:
        self._load_tasks.pop(request_id, None)
        if request_id != self._load_request_id:
            return
        try:
            self._set_task_progress_busy(
                "正在刷新界面并绘制波形...",
                stage="数据导入",
            )
            self._apply_loaded_waveform(outcome)
            self._finish_task_progress("导入完成 100%", ok=True, stage="数据导入")
        except Exception as exc:
            self._finish_task_progress("导入失败", ok=False, stage="数据导入")
            QMessageBox.critical(self, "加载失败", str(exc))
        finally:
            self._set_load_busy(False)

    def _on_background_load_failed(
        self,
        request_id: int,
        _path: str,
        message: str,
    ) -> None:
        self._load_tasks.pop(request_id, None)
        if request_id != self._load_request_id:
            return
        self._set_load_busy(False)
        self._finish_task_progress("导入失败", ok=False, stage="数据导入")
        if _path.startswith("scope://"):
            self.lbl_top_status.setText(message)
            self.statusBar().showMessage(message)
            return
        QMessageBox.critical(self, "加载失败", message)

    def _clear_manual_adjustments(self, *, reset_plot: bool = True) -> None:
        self._manual_intervals.clear()
        self._manual_extreme_values.clear()
        self._manual_extreme_references.clear()
        self._manual_short_current.clear()
        self._manual_turn_on_current = None
        self._manual_energy.clear()
        self._manual_delta_vce.clear()
        self._manual_dvdt.clear()
        self._manual_didt.clear()
        self._manual_trr_measure = None
        self._manual_waveform_source = ""
        self._manual_pulse_pair = None
        self._active_slope_param = None
        self._active_parameter_context_key = None
        self._pending_parameter_local_view_restore = None
        self._parameter_local_views.clear()
        self._default_cursor_context_cache.clear()
        if reset_plot:
            self.wave_plot.reset_interaction_state()

    def _logical_roles_affected_by_channel_transform(
        self, source_key: str
    ) -> set[str]:
        """Return logical waveform roles changed by one display inversion.

        Math dependencies are followed so an inverted CH source also invalidates
        a role mapped to a derived MATH trace.  The result is based only on the
        current channel mapping; no sample path or operating-point special case
        participates.
        """

        base = normalize_channel_reference(source_key).lstrip("-")
        if not base:
            return set()
        affected_sources = {base}
        bundle = self.bundle
        formulas = (
            getattr(getattr(bundle, "meta", None), "channel_math_formulas", {})
            if bundle is not None
            else {}
        )
        pending = {
            normalize_channel_reference(key).lstrip("-"): str(expr or "")
            for key, expr in formulas.items()
        }
        changed = True
        while changed:
            changed = False
            for output, expr in pending.items():
                refs = {
                    normalize_channel_reference(ref).lstrip("-")
                    for ref in re.findall(r"\b(?:CH[1-8]|MATH\d+)\b", expr.upper())
                }
                if output and output not in affected_sources and refs & affected_sources:
                    affected_sources.add(output)
                    changed = True

        profile = self.profile
        role_channels = {
            "vge": profile.vge,
            "vce": profile.vce,
            "ic": profile.ic,
            "il": profile.il,
            "irr": profile.irr,
            "v_diode": profile.v_diode,
            "vge_other": profile.vge_other,
            "vdesat": profile.vdesat,
        }
        roles = {
            role
            for role, channel in role_channels.items()
            if normalize_channel_reference(channel).lstrip("-") in affected_sources
        }
        if profile.ic_from_sum_irr_il and roles & {"irr", "il"}:
            roles.add("ic")
        if profile.irr_from_ic_minus_il and roles & {"ic", "il"}:
            roles.add("irr")
        return roles

    def _manual_parameter_waveform_roles(
        self, section: str, name: str
    ) -> set[str]:
        """Logical waveforms whose transform makes a saved card state stale."""

        if name == "ΔVce":
            return {"vce"}
        if name == "dv/dt":
            return {"v_diode" if section == "反向恢复" else "vce"}
        if name == "di/dt":
            return {"irr" if section == "反向恢复" else "ic"}
        if name in {"Eoff", "Eon"}:
            return {"vce", "ic"}
        if name == "Err":
            return {"irr", "v_diode"}
        if name in {"Pmax", "Pdmax"}:
            return (
                {"irr", "v_diode"}
                if section == "反向恢复"
                else {"vce", "ic"}
            )
        if name in {"Irr", "Trr"}:
            return {"irr"}
        if name == "Vrr":
            return {"v_diode"}
        if name == "开通电流":
            return {"ic"}
        if name == "串扰电压":
            return {"vge_other"}
        if section == "短路过程":
            short_roles = {
                "短路电流Imax": {"ic"},
                "短路时间Tsc": {"ic", "vge"},
                "短路能量Esc_本管": {"ic", "vce"},
                "短路能量Esc_对管": {"ic", "v_diode"},
                "应力Vpeak_本管": {"vce", "vge"},
                "应力Vpeak_对管": {"v_diode", "vge"},
                "Desat动作时间": {"vge", "vdesat"},
            }
            if name in short_roles:
                return short_roles[name]

        roles = {
            role
            for role in self._cursor_endpoint_channels_for_param(section, name)
            if role
        }
        primary = self._channel_for_param(section, name)
        if primary:
            roles.add(primary)
        return roles

    def _invalidate_manual_adjustments_for_channel_transform(
        self, source_key: str
    ) -> set[str]:
        """Drop only saved card state whose source waveform changed sign."""

        affected_roles = self._logical_roles_affected_by_channel_transform(source_key)
        if not affected_roles:
            return set()

        for cache_name in (
            "_manual_intervals",
            "_manual_extreme_values",
            "_manual_extreme_references",
            "_manual_short_current",
            "_manual_energy",
            "_manual_delta_vce",
            "_manual_dvdt",
            "_manual_didt",
        ):
            cache = getattr(self, cache_name, {})
            for key in list(cache):
                if self._manual_parameter_waveform_roles(*key) & affected_roles:
                    cache.pop(key, None)
        if "ic" in affected_roles:
            self._manual_turn_on_current = None
        if "irr" in affected_roles:
            self._manual_trr_measure = None
        return affected_roles

    def _sync_plot_math_to_bundle(self) -> None:
        if self.bundle is None:
            return
        plot_source = str(getattr(self.wave_plot, "_loaded_source_path", "") or "")
        bundle_source = str(self.bundle.meta.source_path or "")
        if plot_source and bundle_source and plot_source != bundle_source:
            return
        math_channels = self.wave_plot.export_user_math_channels()
        for key, (raw, expr, scale, offset) in math_channels.items():
            if len(raw) != self.bundle.n:
                continue
            self.bundle.channels[key] = np.asarray(raw, dtype=np.float64).copy()
            self.bundle.meta.channel_math_formulas[key] = expr
            self.bundle.meta.computed_math_channels.add(key)
            unit = self.wave_plot._unit_for_channel(key)
            if unit:
                self.bundle.meta.channel_units[key] = unit
            if scale is not None:
                self.bundle.meta.channel_vdiv[key] = float(scale)
            if offset is not None:
                self.bundle.meta.channel_y_position[key] = float(offset)

    def _loaded_status_message(
        self,
        outcome: _WaveformLoadOutcome,
        inferred: ChannelMapping | None,
    ) -> str:
        mode = parse_test_mode(self.cfg.test_mode.mode)
        if mode == TestMode.OFFSET_MEASUREMENT:
            extract_label = "偏移测量准备"
        else:
            extract_label = "提取" if outcome.result is not None else "参数尝试"
        source_label = "已读取示波器" if outcome.bundle.meta.source_kind == "scope" else "已加载"
        msg = (
            f"{source_label}: {Path(outcome.path).name}  |  "
            f"读取 {outcome.load_ms:.0f} ms  {extract_label} {outcome.extract_ms:.0f} ms"
        )
        if outcome.bundle.meta.source_kind == "scope":
            msg += (
                f"（完整记录 {len(outcome.bundle.channels)} 通道 × "
                f"{outcome.bundle.n} 点/通道）"
            )
        if outcome.mapping_custom:
            msg += "（已应用自定义通道映射）"
        elif inferred is not None:
            if outcome.inferred_source == "trend":
                msg += "（已按波形趋势识别通道）"
            else:
                msg += "（已按通道标签识别通道）"
        if outcome.result is None and mode != TestMode.OFFSET_MEASUREMENT:
            if outcome.bundle.meta.source_kind == "scope":
                # USB acquisition and parameter extraction are independent:
                # once samples are available, the import is successful even
                # when the current record cannot produce DPT parameters.
                msg += "（当前波形已完整加载；参数计算未生成结果）"
            else:
                reason = outcome.extraction_error or "当前波形不满足该模式的自动计算条件"
                msg += f"（参数未计算：{reason}）"
        elif mode == TestMode.OFFSET_MEASUREMENT:
            msg += "（偏移测量模式：未运行参数计算）"
        if outcome.bundle.meta.channel_vdiv:
            msg += f"（已应用源垂直刻度 {len(outcome.bundle.meta.channel_vdiv)} 通道）"
        return msg

    def _extraction_placeholder_detail(
        self,
        error: str,
        *,
        source_kind: str = "file",
    ) -> str:
        reason = error.strip() or "当前波形不满足该模式的自动计算条件。"
        if source_kind == "scope":
            return (
                "示波器当前波形已完整加载并显示。"
                f"参数计算未生成结果；这不影响波形查看。计算信息：{reason}"
            )
        return f"当前波形已加载，参数未计算。原因：{reason}"

    @staticmethod
    def _offset_source_label(key: str, label: str | None = None) -> str:
        raw = str(key or "")
        display = str(label or "").strip()
        if not display:
            m = re.fullmatch(r"CH(\d+)", raw.upper())
            if m:
                display = f"Ch {m.group(1)}"
            else:
                m = re.fullmatch(r"MATH(\d+)", raw.upper())
                display = f"Math {m.group(1)}" if m else raw
        if display.upper().replace(" ", "") == raw.upper():
            return display
        return f"{display} ({raw})"

    @staticmethod
    def _offset_source_display_name(key: str) -> str:
        raw = str(key or "").upper()
        m = re.fullmatch(r"CH(\d+)", raw)
        if m:
            return f"Ch {m.group(1)}"
        m = re.fullmatch(r"MATH(\d+)", raw)
        if m:
            return f"Math {m.group(1)}"
        return raw or "波形"

    def _offset_source_options(self) -> list[tuple[str, str]]:
        if self.bundle is None:
            return []
        out: list[tuple[str, str]] = []
        trace_items = getattr(self.wave_plot, "_trace_items", {})
        keys = list(trace_items) if trace_items else list(self.bundle.channels)
        for key in keys:
            key = normalize_channel_reference(key)
            label = getattr(self.wave_plot, "_trace_legend", {}).get(
                key,
                self.bundle.meta.channel_labels.get(key, ""),
            )
            out.append((key, self._offset_source_label(key, label)))
        return out

    def _offset_source_available(self, source_key: str) -> bool:
        source = normalize_channel_reference(source_key)
        if not source:
            return False
        trace_items = getattr(self.wave_plot, "_trace_items", {})
        if trace_items:
            return source in trace_items
        return bool(self.bundle is not None and source in self.bundle.channels)

    def _default_offset_measurements_for_bundle(self) -> list[tuple[str, str, str]]:
        if self.bundle is None:
            return []
        available = {key for key, _label in self._offset_source_options()}
        out: list[tuple[str, str, str]] = []
        for source_key, metric_key, range_key in self.bundle.meta.offset_measurements:
            source = normalize_channel_reference(source_key)
            metric = str(metric_key)
            if source not in available or metric not in OFFSET_MEASUREMENT_BY_KEY:
                continue
            item = (source, metric, normalize_offset_range_key(range_key))
            if item not in out:
                out.append(item)
        return out

    def _offset_source_unit(self, source_key: str) -> str:
        try:
            return self.wave_plot._unit_for_channel(source_key)
        except Exception:
            return ""

    @staticmethod
    def _offset_value_text(value: float) -> str:
        try:
            v = float(value)
        except (TypeError, ValueError):
            return "—"
        if not np.isfinite(v):
            return "—"
        if abs(v) >= 100:
            return f"{v:.2f}"
        if abs(v) >= 1:
            return f"{v:.3f}"
        if abs(v) >= 0.01 or v == 0:
            return f"{v:.4f}"
        return f"{v:.4e}"

    def _offset_range_label(self, range_key: str) -> str:
        return OFFSET_RANGE_LABELS.get(str(range_key), "全波形")

    def _offset_default_unit(self, spec: tuple[str, str, str]) -> str:
        source_key, metric_key, _range_key = spec
        return offset_measurement_unit(
            metric_key,
            self._offset_source_unit(source_key),
        )

    def _offset_range_window_s(self, range_key: str) -> tuple[float, float] | None:
        if self.bundle is None or self.bundle.t.size == 0:
            return None
        key = normalize_offset_range_key(range_key)
        if key == "cursor":
            cursors = self._offset_cursor_window_for_current_waveform()
            if cursors is None:
                cursors = self.wave_plot.cursors_t_us()
                if (
                    cursors is not None
                    and parse_test_mode(self.cfg.test_mode.mode)
                    == TestMode.OFFSET_MEASUREMENT
                ):
                    self._save_offset_cursor_window(cursors[0], cursors[1])
            if cursors is not None:
                a_us, b_us = cursors
                return float(a_us) * 1e-6, float(b_us) * 1e-6
        elif key == "screen":
            screen = self.wave_plot.current_x_range_us()
            if screen is not None:
                a_us, b_us = screen
                return float(a_us) * 1e-6, float(b_us) * 1e-6
        return float(self.bundle.t[0]), float(self.bundle.t[-1])

    def _offset_series_for_range(
        self,
        source_key: str,
        range_key: str,
    ) -> tuple[np.ndarray, np.ndarray]:
        if self.bundle is None:
            return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
        source = normalize_channel_reference(source_key)
        t_us = getattr(self.wave_plot, "_trace_t_us", None)
        y_current = self.wave_plot.current_display_raw(source)
        if t_us is not None and y_current is not None:
            t = np.asarray(t_us, dtype=np.float64) * 1e-6
            y = np.asarray(y_current, dtype=np.float64)
            if t.size != y.size:
                return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
        else:
            channel = self.bundle.maybe_get(source)
            if channel is None:
                return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
            t = np.asarray(self.bundle.t, dtype=np.float64)
            y = np.asarray(channel, dtype=np.float64)
        window = self._offset_range_window_s(range_key)
        if window is None:
            return t, y
        lo, hi = sorted((float(window[0]), float(window[1])))
        mask = (t >= lo) & (t <= hi)
        if not np.any(mask):
            return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
        return t[mask], y[mask]

    def _offset_measurement_rows(
        self,
    ) -> tuple[
        list[tuple[str, str, str, str, str, str]],
        list[tuple[str, str, str]],
    ]:
        if self.bundle is None:
            return [], []
        available = {key for key, _label in self._offset_source_options()}
        rows: list[tuple[str, str, str, str, str, str]] = []
        row_specs: list[tuple[str, str, str]] = []
        for source_key, metric_key, range_key in self._offset_measurements:
            if source_key not in available or metric_key not in OFFSET_MEASUREMENT_BY_KEY:
                continue
            range_key = normalize_offset_range_key(range_key)
            row_spec = (source_key, metric_key, range_key)
            t_range, raw = self._offset_series_for_range(source_key, range_key)
            value = calculate_offset_measurement(t_range, raw, metric_key)
            spec = OFFSET_MEASUREMENT_BY_KEY[metric_key]
            name = spec.label.replace("\n", " ")
            base_unit = self._offset_default_unit(row_spec)
            unit = auto_offset_measurement_unit(value, base_unit)
            display_value = convert_offset_measurement_value(
                value,
                base_unit,
                unit,
            )
            rows.append(
                (
                    self._offset_source_display_name(source_key),
                    name,
                    unit,
                    self._offset_range_label(range_key),
                    self._offset_value_text(display_value),
                    self.wave_plot.trace_color(source_key),
                )
            )
            row_specs.append(row_spec)
        return rows, row_specs

    def _refresh_offset_measurement_table(self, *, update_auxiliary: bool = False) -> None:
        sources = self._offset_source_options()
        rows, row_specs = self._offset_measurement_rows()
        self.result_table.set_offset_sources(sources)
        self.result_table.show_offset_measurements(
            rows,
            source_count=len(sources),
            row_specs=row_specs,
        )
        self.result_table.setMaximumWidth(self.result_table.preferred_panel_width())
        if rows and self.result_table.table.currentRow() < 0:
            self.result_table.table.setCurrentCell(0, 1)
            self.result_table.table.selectRow(0)
        if not self._splitter_user_moved:
            self._sync_splitter_sizes()
        if update_auxiliary:
            self._refresh_offset_auxiliary_from_active()

    def _refresh_offset_auxiliary_from_active(self) -> None:
        if self.bundle is None:
            self.wave_plot.clear_cursor_auxiliary_guides()
            return
        spec = self.result_table.current_offset_measurement_spec()
        if spec is None:
            self.wave_plot.clear_cursor_auxiliary_guides()
            return
        source_key, metric_key, range_key = spec
        window = self._offset_range_window_s(range_key)
        t_range, raw = self._offset_series_for_range(source_key, range_key)
        marker = offset_measurement_marker(t_range, raw, metric_key)
        if marker is None:
            self.wave_plot.clear_cursor_auxiliary_guides()
            return
        t_s, value = marker
        x_range_us = None
        if window is not None:
            lo_s, hi_s = sorted((float(window[0]), float(window[1])))
            if hi_s > lo_s:
                x_range_us = (lo_s * 1e6, hi_s * 1e6)
        self.wave_plot.set_cursor_auxiliary_point(
            source_key,
            float(t_s) * 1e6,
            value,
            show_vertical_guide=True,
            x_range_us=x_range_us,
        )

    def _enter_offset_measurement_mode(
        self,
        outcome: _WaveformLoadOutcome | None = None,
    ) -> None:
        self.result = None
        self.wave_plot.plot_waveforms(
            self.bundle,
            self.profile,
            None,
            reset_source_display_settings=bool(
                outcome is not None
                and outcome.bundle.meta.source_kind == "scope"
            ),
        )
        self.wave_plot.enable_global_cursor_interaction()
        self._apply_offset_cursor_mode_defaults()
        self._restore_offset_cursor_window_to_plot()
        self._refresh_offset_measurement_table(update_auxiliary=True)
        if outcome is not None:
            self.statusBar().showMessage(
                self._loaded_status_message(outcome, outcome.inferred)
            )
        else:
            self.statusBar().showMessage("偏移测量：波形已加载，可自定义添加测量项")

    def _on_offset_measurement_add_requested(
        self, source_key: str, metric_key: str, range_key: str = "screen"
    ) -> None:
        if self.bundle is None:
            return
        source_key = normalize_channel_reference(source_key)
        if not self._offset_source_available(source_key):
            return
        if metric_key not in OFFSET_MEASUREMENT_BY_KEY:
            return
        range_key = normalize_offset_range_key(range_key)
        pair = (source_key, metric_key, range_key)
        if pair not in self._offset_measurements:
            self._offset_measurements.append(pair)
        self._refresh_offset_measurement_table(update_auxiliary=True)
        label = self._offset_source_display_name(source_key)
        metric = OFFSET_MEASUREMENT_BY_KEY[metric_key].label.replace("\n", " ")
        self.statusBar().showMessage(
            f"已添加偏移测量: {label} · {metric} · {self._offset_range_label(range_key)}"
        )

    def _on_offset_measurement_update_requested(
        self,
        row: int,
        field: str,
        value: str,
    ) -> None:
        if self.bundle is None:
            return
        if row < 0 or row >= len(self._offset_measurements):
            return

        old_spec = self._offset_measurements[row]
        source_key, metric_key, range_key = old_spec
        field = str(field)
        value = str(value)

        if field == "source":
            new_source = normalize_channel_reference(value)
            if not self._offset_source_available(new_source):
                return
            source_key = new_source
        elif field == "metric":
            if value not in OFFSET_MEASUREMENT_BY_KEY:
                return
            metric_key = value
        elif field == "range":
            range_key = normalize_offset_range_key(value)
        else:
            return

        new_spec = (source_key, metric_key, range_key)
        self._offset_measurements[row] = new_spec
        self._refresh_offset_measurement_table(update_auxiliary=True)
        self.statusBar().showMessage(
            f"已更新偏移测量: "
            f"{self._offset_source_display_name(source_key)} · "
            f"{OFFSET_MEASUREMENT_BY_KEY[metric_key].label.replace(chr(10), ' ')} · "
            f"{self._offset_range_label(range_key)}"
        )

    def _on_offset_measurement_delete_requested(
        self, source_key: str, metric_key: str, range_key: str
    ) -> None:
        source_key = str(source_key).upper()
        range_key = normalize_offset_range_key(range_key)
        target = (source_key, metric_key, range_key)
        for idx, item in enumerate(self._offset_measurements):
            normalized = (
                str(item[0]).upper(),
                item[1],
                normalize_offset_range_key(item[2]),
            )
            if normalized == target:
                del self._offset_measurements[idx]
                self._refresh_offset_measurement_table(update_auxiliary=True)
                metric = OFFSET_MEASUREMENT_BY_KEY.get(metric_key)
                metric_label = metric.label.replace("\n", " ") if metric else metric_key
                self.statusBar().showMessage(
                    f"已删除偏移测量: "
                    f"{self._offset_source_display_name(source_key)} · "
                    f"{metric_label} · {self._offset_range_label(range_key)}"
                )
                return

    def _on_offset_measurement_delete_all_requested(self) -> None:
        if not self._offset_measurements:
            return
        self._offset_measurements = []
        self._refresh_offset_measurement_table(update_auxiliary=True)
        self.statusBar().showMessage("已删除全部偏移测量")

    def _apply_loaded_waveform(self, outcome: _WaveformLoadOutcome) -> None:
        path = outcome.path
        inferred = outcome.inferred
        self.bundle = outcome.bundle
        self._current_path = path

        self._set_profile_combos(outcome.guessed)
        self.profile = outcome.profile
        self._mapping_custom = outcome.mapping_custom
        self._update_map_status_label()

        self.cfg.vdc_override = None
        self.lbl_current_file.setText(Path(path).name)
        self.lbl_current_file.setToolTip(path)
        detected_temp_code = _infer_temp_code_from_path(path)
        if detected_temp_code is not None:
            self._set_temperature_code(detected_temp_code)
        self._save_current_setup_selection()
        if self.bundle.meta.source_kind == "file":
            mode = parse_test_mode(self.cfg.test_mode.mode)
            if mode == TestMode.DPT:
                self._merge_recognized_report_conditions(
                    infer_dpt_report_conditions(path),
                    replace_missing=True,
                )
            elif mode == TestMode.SHORT_CIRCUIT:
                self._merge_recognized_report_conditions(
                    infer_short_report_conditions(path),
                    replace_missing=True,
                )
        self._slope_ranges = self._load_slope_ranges()
        self.cfg.slope_ranges = dict(self._slope_ranges)
        self.cfg.short_circuit_tsc_range = self._load_short_circuit_tsc_range()
        self.result_table.set_slope_ranges(self._slope_ranges)
        self._clear_manual_adjustments()
        self._offset_measurements = self._default_offset_measurements_for_bundle()
        if self.bundle.meta.source_kind == "file":
            set_last_open_path(path)

        if parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT:
            self._enter_offset_measurement_mode(outcome)
            return

        if outcome.result is None:
            self.result = None
            mode_label = MODE_UI_LABELS[parse_test_mode(self.cfg.test_mode.mode)]
            self.result_table.set_mode_placeholder(
                mode_label,
                self._extraction_placeholder_detail(
                    outcome.extraction_error,
                    source_kind=self.bundle.meta.source_kind,
                ),
            )
            self.result_table.setMaximumWidth(
                self.result_table.preferred_panel_width()
            )
            if not self._splitter_user_moved:
                self._sync_splitter_sizes()
            self.wave_plot.plot_waveforms(
                self.bundle,
                self.profile,
                None,
                reset_source_display_settings=(
                    self.bundle.meta.source_kind == "scope"
                ),
            )
            self.statusBar().showMessage(self._loaded_status_message(outcome, inferred))
            return
        self.result = outcome.result
        self._apply_detected_short_imax(self.result)
        self.result_table.set_result(self.result)
        if self.result.detected_pulse_count > 0:
            self._update_pulse_toolbar(
                self.result.detected_pulse_count,
                self.result.off_pulse_index,
                self.result.on_pulse_index,
            )
        self.result_table.setMaximumWidth(self.result_table.preferred_panel_width())
        if not self._splitter_user_moved:
            self._sync_splitter_sizes()
        self.wave_plot.plot_waveforms(
            self.bundle,
            self.profile,
            self.result,
            reset_source_display_settings=(
                self.bundle.meta.source_kind == "scope"
            ),
        )
        self.statusBar().showMessage(self._loaded_status_message(outcome, inferred))

    def _load_file(
        self,
        path: str,
        *,
        background: bool = False,
        raise_on_error: bool = False,
    ) -> None:
        """加载波形。``raise_on_error`` 供 API 调用方取回原始异常。"""
        if background:
            self._start_background_load(path)
            return
        self._begin_task_progress(
            "数据导入",
            TASK_PROGRESS_TOTAL,
            "准备读取原始数据...",
        )
        self.report_progress.repaint()

        def _sync_load_progress(
            value: int,
            total: int,
            label: str,
            eta_phase: str = "",
            eta_completed: int = 0,
            eta_total: int = 0,
        ) -> None:
            self._set_task_progress(
                value,
                total,
                label,
                stage="数据导入",
                eta_phase=eta_phase or None,
                eta_completed=eta_completed,
                eta_total=eta_total,
            )
            self.report_progress.repaint()

        try:
            outcome = _compute_waveform_load_outcome(
                path,
                self._load_cfg_for_new_file(),
                progress_callback=_sync_load_progress,
                fallback_profile=make_profile(
                    str(self.combo_phase.currentData() or self.profile.phase),
                    str(self.combo_bridge.currentData() or self.profile.bridge),
                ),
            )
            self._set_task_progress_busy(
                "正在刷新界面并绘制波形...",
                stage="数据导入",
            )
            self.report_progress.repaint()
            self._apply_loaded_waveform(outcome)
            self._finish_task_progress("导入完成 100%", ok=True, stage="数据导入")
            self.report_progress.repaint()
        except Exception as e:
            self._finish_task_progress("导入失败", ok=False, stage="数据导入")
            self.report_progress.repaint()
            if raise_on_error:
                raise
            self._alert("critical", "加载失败", str(e))

    def _on_slope_range_changed(self, key: str, sr: SlopeRange) -> None:
        old = self._slope_ranges.get(key)
        new = normalize_slope_range(key, sr)
        self._slope_ranges[key] = new
        if old != new:
            for param_key, row_key in SLOPE_ROW_KEYS.items():
                if row_key != key:
                    continue
                section, metric = param_key
                cache = self._manual_dvdt if metric == "dv/dt" else self._manual_didt
                cache.pop(param_key, None)
                self._manual_intervals.pop(param_key, None)
                if metric == "di/dt":
                    ls_name = {
                        "关断过程": "Ls_off",
                        "开通": "Ls_on",
                    }.get(section)
                    if ls_name is not None:
                        self._manual_intervals.pop((section, ls_name), None)
                break
        self._slope_ranges = self._save_slope_ranges(self._slope_ranges)
        self.cfg.slope_ranges = dict(self._slope_ranges)
        self._recalculate()

    def _on_eoff_pre_changed(self, pre_ns: float) -> None:
        self.cfg.energy.eoff_pre_ns = float(pre_ns)
        self._recalculate()

    def _on_short_circuit_tsc_range_changed(self, label: str) -> None:
        normalized = self._save_short_circuit_tsc_range(label)
        self.cfg.short_circuit_tsc_range = normalized
        key = ("短路过程", "短路时间Tsc")
        self._manual_intervals.pop(key, None)
        self._manual_short_current.pop(key, None)
        self._recalculate()

    def _touch_manual_waveform_source(self) -> None:
        if self.bundle is not None:
            self._manual_waveform_source = self.bundle.meta.source_path
        if self.result is not None:
            self._manual_pulse_pair = (
                int(self.result.off_pulse_index),
                int(self.result.on_pulse_index),
            )

    def _manual_cursors_apply_to_current_waveform(self) -> bool:
        if self.bundle is None or self.result is None:
            return False
        if self.bundle.meta.source_path != self._manual_waveform_source:
            return False
        current_pair = (
            int(self.result.off_pulse_index),
            int(self.result.on_pulse_index),
        )
        return self._manual_pulse_pair in (None, current_pair)

    def _save_manual_delta_vce(
        self,
        section: str,
        a_t: float,
        b_t: float,
        ha_v: float,
        hb_v: float,
    ) -> None:
        self._touch_manual_waveform_source()
        self._manual_delta_vce[(section, "ΔVce")] = (
            float(a_t),
            float(b_t),
            float(ha_v),
            float(hb_v),
        )

    def _on_value_clicked(self, section: str, name: str) -> None:
        self._active_parameter_context_key = (section, name)
        # A click starts a new parameter context.  Only the two slope handlers
        # below may opt back into automatic slope reactivation after a
        # recalculation.  Clearing here also covers unavailable/single-pulse
        # early returns, which otherwise resurrected a previously selected
        # di/dt card after a channel or range change.
        self._active_slope_param = None
        is_offset = parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT
        if not is_offset:
            self.result_table.set_active_metric(section, name)
        if is_offset:
            self._refresh_offset_auxiliary_from_active()
            spec = self.result_table.current_offset_measurement_spec()
            if spec is not None:
                _source, _metric, range_key = spec
                self.statusBar().showMessage(
                    f"偏移测量: {section} · {name} · {self._offset_range_label(range_key)}"
                )
            else:
                self.statusBar().showMessage(f"偏移测量: {name}")
            return
        if self._metric_unavailable(section, name):
            self.wave_plot.clear_parameter_cursor_context()
            self.statusBar().showMessage(
                f"{section}-{name}: 缺少关联通道，参数不可用"
            )
            return
        if self.result is not None and self.result.short_circuit_mode:
            if (
                section == "短路过程"
                and name == "Desat动作时间"
                and not self._short_desat_image_available()
            ):
                self.wave_plot.disable_interactive_cursors()
                self.statusBar().showMessage(
                    "短路过程-Desat动作时间: 缺少 Desat 波形通道或参数值，已跳过截图"
                )
                return
            if section == "短路过程" and name in {"短路电流Imax", "短路时间Tsc"}:
                self._enable_short_circuit_current_interaction(name)
                return
            self._enable_generic_parameter_interaction(section, name)
            return
        if (
            self.result is not None
            and self.result.single_pulse_mode
            and section in {"开通", "反向恢复"}
        ):
            self.wave_plot.disable_interactive_cursors()
            self.statusBar().showMessage(
                f"{section}-{name}: 单脉冲模式下该参数不适用"
            )
            return
        if section == "开通" and name == "Ls_on":
            self._enable_commutation_inductance_interaction(section, name)
            return
        if section == "关断过程" and name == "Ls_off":
            self._enable_commutation_inductance_interaction(section, name)
            return
        if section == "开通" and name == "ΔVce":
            self._enable_turn_on_delta_vce_interaction()
            return
        if section == "关断过程" and name == "ΔVce":
            self._enable_turn_off_delta_vce_interaction()
            return
        if name == "dv/dt":
            self._enable_dvdt_interaction(section)
            return
        if name == "di/dt":
            self._enable_didt_interaction(section)
            return
        if name in {"Pmax", "Pdmax"}:
            self._enable_power_interaction(section)
            return
        if name in {"Eoff", "Eon", "Err"}:
            self._enable_energy_interaction(section, name)
            return
        if section == "反向恢复" and name == "Irr":
            self._enable_irr_interaction()
            return
        if section == "反向恢复" and name == "Trr":
            self._enable_trr_interaction()
            return
        if section == "开通" and name == "开通电流":
            self._enable_turn_on_current_interaction()
            return
        if name == "串扰电压" and section in {"关断过程", "开通"}:
            self._enable_crosstalk_interaction(section)
            return
        self._enable_generic_parameter_interaction(section, name)

    @staticmethod
    def _local_view_keys_for_parameter(
        section: str, name: str
    ) -> tuple[tuple[str, str], ...]:
        """Return the parameter keys that intentionally share one X-axis page."""

        if section == "开通" and name in _TURN_ON_TIMING_LOCAL_VIEW_NAMES:
            return tuple(
                ("开通", timing_name)
                for timing_name in ("Ton", "Td_on", "Tr")
            )
        return ((section, name),)

    def _store_parameter_local_view(
        self,
        key: tuple[str, str],
        window: tuple[float, float],
    ) -> None:
        value = (float(window[0]), float(window[1]))
        for view_key in self._local_view_keys_for_parameter(*key):
            self._parameter_local_views[view_key] = value

    def _stored_parameter_local_view(
        self,
        key: tuple[str, str],
    ) -> tuple[float, float] | None:
        for view_key in self._local_view_keys_for_parameter(*key):
            window = self._parameter_local_views.get(view_key)
            if window is not None:
                return window
        return None

    def _on_result_value_clicked(self, section: str, name: str) -> None:
        """Handle a real table click, then perform one live-scope refresh."""

        key = (section, name)
        previous_key = self.__dict__.get("_active_parameter_context_key")
        current_local_window = self.wave_plot.current_local_x_window_us()
        if previous_key is not None and current_local_window is not None:
            store_local_view = getattr(self, "_store_parameter_local_view", None)
            if callable(store_local_view):
                store_local_view(previous_key, current_local_window)
        get_local_view = getattr(self, "_stored_parameter_local_view", None)
        owned_window = get_local_view(key) if callable(get_local_view) else None
        pending = getattr(self, "_pending_parameter_local_view_restore", None)
        restore_window = (
            pending[1]
            if pending is not None and pending[0] == key
            else None
        )
        self._pending_parameter_local_view_restore = None
        self._on_value_clicked(section, name)
        if self._metric_unavailable(section, name):
            return
        if owned_window is not None:
            # Every card owns its last local page.  Re-clicking or returning
            # from another parameter restores that page instead of applying
            # the automatic event anchor again.
            if self.wave_plot.restore_local_x_window_us(owned_window):
                restored = self.wave_plot.current_local_x_window_us()
                if restored is not None:
                    store_local_view = getattr(
                        self, "_store_parameter_local_view", None
                    )
                    if callable(store_local_view):
                        store_local_view(key, restored)
        elif restore_window is not None:
            cursor_times = self.wave_plot.visible_parameter_cursor_times_us()
            if (
                cursor_times is not None
                and self.wave_plot.local_x_window_contains_times_us(
                    restore_window,
                    *cursor_times,
                )
            ):
                if self.wave_plot.restore_local_x_window_us(restore_window):
                    restored = self.wave_plot.current_local_x_window_us()
                    if restored is not None:
                        store_local_view = getattr(
                            self, "_store_parameter_local_view", None
                        )
                        if callable(store_local_view):
                            store_local_view(key, restored)
        QTimer.singleShot(0, self._start_scope_sync_from_plot)

    def _on_plot_zoom_sync_requested(self, zoom_enabled: bool) -> None:
        if zoom_enabled:
            self._pending_parameter_local_view_restore = None
        else:
            active_metric = self.result_table._active_metric
            recent_window = self.wave_plot.recent_local_x_window_us()
            if active_metric is not None and recent_window is not None:
                self._store_parameter_local_view(active_metric, recent_window)
            self._pending_parameter_local_view_restore = (
                (active_metric, recent_window)
                if active_metric is not None and recent_window is not None
                else None
            )
        self._start_scope_sync_from_plot(zoom_enabled)

    def _start_scope_sync_from_plot(self, zoom_enabled: bool | None = None) -> None:
        bundle = self.bundle
        if (
            bundle is None
            or bundle.meta.source_kind != "scope"
            or not bundle.meta.instrument_resource
        ):
            return
        snapshot = (
            self.wave_plot.scope_view_snapshot()
            if zoom_enabled is not None
            else self.wave_plot.scope_cursor_snapshot()
        )
        if snapshot is None:
            return
        state = ScopeViewState(
            record_start_s=float(bundle.t[0]),
            record_stop_s=float(bundle.t[-1]),
            zoom_enabled=True if zoom_enabled is None else bool(zoom_enabled),
            **snapshot,
        )
        self._scope_sync_request_id += 1
        request_id = self._scope_sync_request_id
        task = _ScopeSyncTask(
            request_id,
            bundle.meta.instrument_resource,
            state,
        )
        task.signals.finished.connect(self._on_scope_sync_finished)
        task.signals.failed.connect(self._on_scope_sync_failed)
        self._scope_sync_tasks[request_id] = task
        self.statusBar().showMessage("正在同步软件窗口与光标到示波器...")
        self._scope_io_pool.start(task)

    def _on_scope_sync_finished(self, request_id: int) -> None:
        self._scope_sync_tasks.pop(request_id, None)
        if request_id != self._scope_sync_request_id:
            return
        self.statusBar().showMessage("示波器已同步当前软件窗口与光标")

    def _on_scope_sync_failed(self, request_id: int, message: str) -> None:
        self._scope_sync_tasks.pop(request_id, None)
        if request_id != self._scope_sync_request_id:
            return
        self.statusBar().showMessage(f"示波器同步失败：{message}")

    def _metric_unavailable(self, section: str, name: str) -> bool:
        return (
            self.result is not None
            and self.result.is_metric_unavailable(section, name)
        )

    def _dvdt_channel(self, section: str) -> str:
        return "v_diode" if section == "反向恢复" else "vce"

    # ---- 平稳区 (max+min)/2 工具：横向光标取"震荡结束后平台有效值" ----
    def _window_mid(self, arr: np.ndarray, t_lo_us: float, t_hi_us: float) -> float | None:
        """[t_lo,t_hi]µs 窗内波形 (max+min)/2（带符号，贴真实波形）。"""
        if self.bundle is None:
            return None
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t_lo_us, t_hi_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t_lo_us, t_hi_us) * 1e-6, side="right"))
        i0 = max(0, min(i0, len(arr) - 1))
        i1 = max(i0 + 1, min(i1, len(arr)))
        seg = np.asarray(arr[i0:i1], dtype=np.float64)
        if len(seg) < 2:
            return None
        return 0.5 * (float(np.max(seg)) + float(np.min(seg)))

    def _vge_focus_edge_start_us(self, section: str) -> float | None:
        """默认局部视图锚点：在 IEC 10/90 计时点附近前探 Vge 边沿起始点。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        segs = self.result.segments
        t = self.bundle.t
        vge = np.asarray(self.bundle.get(self.profile.vge), dtype=np.float64)
        dt = max(float(self.bundle.dt), 1e-15)
        n = len(t)
        if n < 20 or len(vge) != n:
            return None

        def _cross_start_us(
            w0: int,
            w1: int,
            v_lo: float,
            v_hi: float,
            direction: str,
            levels: tuple[float, ...],
        ) -> float | None:
            if w1 <= w0 + 10:
                return None
            if abs(v_hi - v_lo) < 1.0:
                return None
            ts = t[w0 : w1 + 1]
            vge_s = smooth(vge[w0 : w1 + 1], dt, self.cfg.smoothing.detect_window_ns)
            starts: list[float] = []
            for pct in levels:
                tv = crossing_time(
                    ts,
                    vge_s,
                    threshold_value(v_lo, v_hi, pct),
                    direction,
                    start=0,
                )
                if tv is not None and np.isfinite(tv):
                    starts.append(float(tv))
            if not starts:
                return None
            return min(starts) * 1e6

        reference_us: float | None = None
        if section == "关断过程":
            try:
                inst = self._turn_off_timing_instants()
                if inst.t_v90_s is not None:
                    reference_us = float(inst.t_v90_s * 1e6)
            except Exception:
                reference_us = None
            pulse1_on = int(segs.pulse1_on)
            off_idx = int(segs.pulse1_off)
            pulse2_on = int(segs.pulse2_on)
            p1w = max(10, off_idx - pulse1_on)
            gap12 = max(10, pulse2_on - off_idx)
            pre_hi = max(int(50e-9 / dt), int(0.03 * p1w))
            post_lo = max(int(80e-9 / dt), int(0.06 * gap12))

            hi0 = max(0, min(pulse1_on, n - 2))
            hi1 = max(hi0 + 20, min(off_idx - pre_hi, n - 1))
            if hi1 <= hi0 + 5:
                hi1 = max(hi0 + 20, min(off_idx - int(15e-9 / dt), n - 1))
            lo0 = min(n - 1, max(off_idx + int(150e-9 / dt), hi1 + 10))
            lo1 = max(lo0 + 20, min(pulse2_on - post_lo, n - 1))
            if lo1 <= lo0 + 5:
                lo1 = max(lo0 + 20, min(off_idx + int(2e-6 / dt), n - 1))
            if hi1 <= hi0 + 5 or lo1 <= lo0 + 5:
                return None

            fall_span = max(int(1.2e-6 / dt), int(0.25 * p1w), int(0.5 * gap12))
            w0 = max(0, pulse1_on, off_idx - fall_span)
            if reference_us is not None:
                ref_idx = int(np.searchsorted(t, reference_us * 1e-6, side="left"))
                w0 = max(w0, ref_idx - int(350e-9 / dt))
            w1 = min(n - 1, off_idx)
            v_hi = float(np.percentile(vge[hi0:hi1], 95))
            v_lo = float(np.percentile(vge[lo0:lo1], 5))
            edge_us = _cross_start_us(w0, w1, v_lo, v_hi, "falling", (0.98, 0.95, 0.90))
            if edge_us is None:
                return None
            if reference_us is not None:
                edge_us = min(reference_us, max(edge_us, reference_us - 0.25))
            return edge_us

        if section in {"开通", "反向恢复"}:
            try:
                inst = self._turn_on_timing_instants()
                if inst.t_v10_s is not None:
                    reference_us = float(inst.t_v10_s * 1e6)
            except Exception:
                reference_us = None
            pulse1_off = int(segs.pulse1_off)
            on_idx = int(segs.pulse2_on)
            pulse2_off = int(segs.pulse2_off)
            same_pulse = on_idx <= pulse1_off
            gap12 = max(10, on_idx - pulse1_off) if not same_pulse else max(10, on_idx)
            p2w = max(10, pulse2_off - on_idx)
            pre_lo = max(int(50e-9 / dt), int(0.05 * gap12))
            post_hi = max(int(80e-9 / dt), int(0.06 * p2w))

            if same_pulse:
                lo0 = max(0, on_idx - int(500e-9 / dt))
                lo1 = max(lo0 + 20, min(on_idx - pre_lo, n - 1))
            else:
                lo0 = min(n - 1, max(pulse1_off + int(150e-9 / dt), 0))
                lo1 = max(lo0 + 20, min(on_idx - pre_lo, n - 1))
            if lo1 <= lo0 + 5:
                lo1 = max(lo0 + 20, min(on_idx - int(15e-9 / dt), n - 1))
            hi0 = min(n - 1, max(on_idx + int(150e-9 / dt), lo1 + 10))
            hi1 = max(hi0 + 20, min(pulse2_off - post_hi, n - 1))
            if lo1 <= lo0 + 5 or hi1 <= hi0 + 5:
                return None

            rise_span = max(int(1.2e-6 / dt), int(0.25 * gap12), int(0.5 * p2w))
            w0 = max(0, on_idx - rise_span) if same_pulse else max(0, pulse1_off, on_idx - rise_span)
            if reference_us is not None:
                ref_idx = int(np.searchsorted(t, reference_us * 1e-6, side="left"))
                w0 = max(w0, ref_idx - int(350e-9 / dt))
            w1 = min(n - 1, on_idx)
            v_lo = float(np.percentile(vge[lo0:lo1], 5))
            v_hi = float(np.percentile(vge[hi0:hi1], 95))
            edge_us = _cross_start_us(w0, w1, v_lo, v_hi, "rising", (0.02, 0.05, 0.10))
            if edge_us is None:
                return None
            if reference_us is not None:
                edge_us = min(reference_us, max(edge_us, reference_us - 0.25))
            return edge_us

        return None

    def _switching_focus_anchor_us(self, section: str) -> float | None:
        """参数局部视图锚点：关断看 Vge 下降起始，开通/反向恢复看 Vge 抬升起始。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        edge_start_us = self._vge_focus_edge_start_us(section)
        if edge_start_us is not None:
            return edge_start_us
        segs = self.result.segments
        if section == "关断过程":
            try:
                inst = self._turn_off_timing_instants()
                if inst.t_v90_s is not None:
                    return float(inst.t_v90_s * 1e6)
            except Exception:
                pass
            idx = int(segs.pulse1_off)
        elif section in {"开通", "反向恢复"}:
            try:
                inst = self._turn_on_timing_instants()
                if inst.t_v10_s is not None:
                    return float(inst.t_v10_s * 1e6)
            except Exception:
                pass
            idx = int(segs.pulse2_on)
        else:
            return None
        if idx < 0 or idx >= len(self.bundle.t):
            return None
        return float(self.bundle.t[idx] * 1e6)

    def _settle_onset_us(self, section: str, name: str) -> float | None:
        """Return the display-only post-spike settling onset time in microseconds.

        The signal and authoritative peak are selected from the switching
        section.  This helper only reads waveform/result data; it never writes
        extraction fields or changes A/B, Ha/Hb, or any measured value.
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = np.asarray(self.bundle.t, dtype=np.float64)
        if t.size == 0:
            return None

        from dpt_extractor.models.waveform import bundle_total_current

        signal: np.ndarray | None = None
        peak_point: tuple[int, float] | None = None
        if section == "关断过程":
            vce = self.bundle.maybe_get(self.profile.vce)
            if vce is not None:
                signal = np.asarray(vce, dtype=np.float64)
                peak_point = self._default_extreme_peak_point(
                    section, "Vce_off_max"
                )
        elif section == "开通":
            signal = np.asarray(
                bundle_total_current(self.bundle, self.profile),
                dtype=np.float64,
            )
            peak_point = self._default_extreme_peak_point(section, "Ic_on_max")
        elif section == "反向恢复":
            vd = self.bundle.maybe_get(self.profile.v_diode)
            if vd is not None:
                # 恢复过冲必须取本事件内的 Vd 峰值：Vrr 的权威 argmax 覆盖整段
                # turn_on，某些工况会落到脉冲末段而不是恢复主瓣，用它做回落起点
                # 会把窗口拖离 A/B（实测偏 2.4us）。这里只在反向恢复事件窗内选峰，
                # 仍只用于显示取景，不写回任何结果字段。
                vd_abs = np.abs(np.asarray(vd, dtype=np.float64))
                n_all = int(vd_abs.size)
                rr0, rr1 = self.result.segments.reverse_recovery
                dt_all = float(self.bundle.dt) if self.bundle.dt else 0.0
                pad_lo = int(round(50e-9 / dt_all)) if dt_all > 0 else 0
                pad_hi = int(round(300e-9 / dt_all)) if dt_all > 0 else 0
                lo = max(0, int(rr0) - pad_lo)
                hi = min(n_all - 1, int(rr1) + pad_hi)
                peak_point = None
                if hi > lo and np.any(np.isfinite(vd_abs[lo : hi + 1])):
                    peak_idx_rr = lo + int(np.nanargmax(vd_abs[lo : hi + 1]))
                    peak_val_rr = float(vd_abs[peak_idx_rr])
                    # 只有真实存在“过冲后回落”时才用电压；Vd 在本事件内基本平直
                    # （峰值只比阻断平台高几伏）时没有可用的回落起点，按用户口径
                    # 退回开通电流。
                    p_lo = min(n_all - 1, peak_idx_rr + (pad_hi if dt_all > 0 else 0))
                    p_hi = min(n_all - 1, peak_idx_rr + (2 * pad_hi if dt_all > 0 else 0))
                    if p_hi > p_lo:
                        band = vd_abs[p_lo : p_hi + 1]
                        band = band[np.isfinite(band)]
                        plateau_est = float(np.median(band)) if band.size else peak_val_rr
                        if peak_val_rr - plateau_est >= max(
                            5.0, 0.02 * abs(plateau_est)
                        ):
                            signal = vd_abs
                            peak_point = (peak_idx_rr, peak_val_rr)
                if peak_point is None:
                    signal = np.asarray(
                        bundle_total_current(self.bundle, self.profile),
                        dtype=np.float64,
                    )
                    peak_point = self._default_extreme_peak_point(section, "Irr")
            else:
                signal = np.asarray(
                    bundle_total_current(self.bundle, self.profile),
                    dtype=np.float64,
                )
                peak_point = self._default_extreme_peak_point(section, "Irr")
        if signal is None or peak_point is None or signal.size != t.size:
            return None

        peak_idx = int(peak_point[0])
        n = int(t.size)
        dt = float(self.bundle.dt)
        if peak_idx < 0 or peak_idx >= n or not np.isfinite(dt) or dt <= 0.0:
            return None

        smooth_points = max(1, int(round(5e-9 / dt)))
        kernel = np.ones(smooth_points, dtype=np.float64) / float(smooth_points)
        smoothed = np.convolve(signal, kernel, mode="same")
        peak_smoothed = float(smoothed[peak_idx])
        if not np.isfinite(peak_smoothed):
            return None

        plateau_start = min(n - 1, peak_idx + int(round(0.4e-6 / dt)))
        plateau_end = min(n - 1, peak_idx + int(round(0.6e-6 / dt)))
        if plateau_end < plateau_start:
            return None
        plateau_values = smoothed[plateau_start : plateau_end + 1]
        plateau_values = plateau_values[np.isfinite(plateau_values)]
        if plateau_values.size == 0:
            return None
        plateau = float(np.median(plateau_values))
        threshold = peak_smoothed - 0.10 * (peak_smoothed - plateau)

        quiet_points = max(1, int(round(50e-9 / dt)))
        last_quiet_start = n - quiet_points
        if last_quiet_start < peak_idx:
            return None
        below_threshold = (smoothed < threshold).astype(np.int32)
        quiet_counts = np.convolve(
            below_threshold,
            np.ones(quiet_points, dtype=np.int32),
            mode="valid",
        )
        candidates = np.flatnonzero(
            quiet_counts[peak_idx : last_quiet_start + 1] == quiet_points
        )
        if candidates.size == 0:
            return None
        settle_candidate = peak_idx + int(candidates[0])

        # The threshold crossing is the first quiet run.  Move back to the last
        # smoothed local maximum before that run to mark where the main fall
        # actually begins, rather than reporting the delayed threshold crossing.
        for idx in range(settle_candidate - 1, peak_idx - 1, -1):
            if idx <= 0 or idx >= n - 1:
                continue
            if (
                np.isfinite(smoothed[idx - 1])
                and np.isfinite(smoothed[idx])
                and np.isfinite(smoothed[idx + 1])
                and smoothed[idx] >= smoothed[idx - 1]
                and smoothed[idx] >= smoothed[idx + 1]
            ):
                return float(t[idx] * 1e6)
        return float(t[peak_idx] * 1e6)
    def _focus_switching_local_view(
        self,
        section: str,
        fallback_t0_us: float,
        fallback_t1_us: float,
        *,
        name: str,
    ) -> None:
        # Gate-semantic timing rows keep the bounded Vge edge as their hard
        # composition anchor.  Non-gate rows keep their real A/B envelope as
        # hard content.  On a first default view, their post-spike settling
        # onset is placed at the geometric centre without changing the span.
        anchor_fraction = PARAM_FOCUS_ANCHOR_FRACTION
        prefer_right_room = False
        composition_anchor_us: float | None = None
        composition_balance_fraction: float | None = None
        center_event_us: float | None = None
        min_margin_fraction = (
            0.10
            if name in EXTREME_MAX_INTERVAL_NAMES
            or name in {"ΔVce", "串扰电压", "Err"}
            else 0.0
        )
        center_required = name in EXTREME_MAX_INTERVAL_NAMES
        if section == "开通" and name in _TURN_ON_TIMING_LOCAL_VIEW_NAMES:
            # Ton 包含 Td_on 与 Tr 的完整开通阶段，三张时序卡统一使用
            # Ton 的默认 required 窗口；实际点击卡片的 A/B 仍由各自语义端点
            # 设置，避免把统一取景误变成光标或参数联动。
            ton_interval = self._parameter_interval_us("开通", "Ton")
            if ton_interval is not None:
                fallback_t0_us, fallback_t1_us = ton_interval
        endpoint_roles = self._cursor_endpoint_channels_for_param(section, name)
        settle_centered = False
        if (
            "vge" not in endpoint_roles
            and (section, name) not in _GATE_TIMING_LOCAL_VIEW_NAMES
        ):
            settle_onset_us = self._settle_onset_us(section, name)
            if settle_onset_us is not None and np.isfinite(settle_onset_us):
                center_event_us = float(settle_onset_us)
                anchor_us = center_event_us
                anchor_fraction = PARAM_FOCUS_EVENT_CENTER_FRACTION
                prefer_right_room = False
                composition_anchor_us = None
                composition_balance_fraction = None
                center_required = False
                min_margin_fraction = 0.0
                settle_centered = True
        if not settle_centered:
            if "vge" not in endpoint_roles:
                lo = min(float(fallback_t0_us), float(fallback_t1_us))
                hi = max(float(fallback_t0_us), float(fallback_t1_us))
                anchor_us = 0.5 * (lo + hi)
                prefer_right_room = True
                vge_anchor_us = (
                    self._switching_focus_anchor_us(section)
                    if section in {"开通", "反向恢复"}
                    else None
                )
                if vge_anchor_us is not None:
                    # The Vge edge supplies the proportional left margin (the
                    # default 12% composition reference), while required A/B
                    # times still decide the feasible window.  Vge is deliberately
                    # not added to the hard envelope: a delayed recovery tail
                    # must remain visible to the right.
                    anchor_us = vge_anchor_us
                    composition_anchor_us = vge_anchor_us
                    anchor_fraction = PARAM_FOCUS_ANCHOR_FRACTION
                    prefer_right_room = True
                    if section == "反向恢复" and name == "Pdmax":
                        # Keep Vge as the auxiliary event reference, while the
                        # power card itself composes its real current A/B midpoint
                        # at the balanced position requested for Pdmax.
                        composition_balance_fraction = RR_POWER_FOCUS_MIDPOINT_FRACTION
                elif (section, name) == ("开通", "开通电流"):
                    # 开通电流的 A/B 本身覆盖 Ic 基线到导通平台。通用右优先
                    # 构图会把 A 推到左边缘；用真实 A/B 中点做平衡构图，
                    # 只改变局部 X 轴取景，不移动光标或改变开通电流计算。
                    anchor_fraction = TURN_ON_CURRENT_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif section == "开通" and name in {"dv/dt", "di/dt"}:
                    # 开通斜率同时需要辨认 Base 与 Top 稳定电压/电流平台。
                    # 仅将 A/B 中点放到约 43% 的平衡位置，避免通用右优先
                    # 把窗口过度推向右侧；A/B 和斜率测量上下文保持不变。
                    anchor_fraction = TURN_ON_SLOPE_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif (section, name) == ("开通", "Ls_on"):
                    # Ls_on 与开通 di/dt 共用 Ic 真实 A/B 积分窗。沿用同一
                    # 平衡比例，避免积分窗被通用右优先构图挤到左侧；只改变
                    # 局部 X 轴取景，不改变积分、A/B 或 Ls_on 数值。
                    anchor_fraction = TURN_ON_LS_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif (section, name) == ("关断过程", "Tf"):
                    # Tf 是 Toff=Td_off+Tf 的末段。通用 30/70 余量分配会把
                    # 很窄的 Tf 区间推得过于靠左；按真实 A/B 中点做比例构图，
                    # 不增加固定前态时间，也不改变 A/B 或 Tf 的计算结果。
                    anchor_fraction = TF_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif (section, name) == ("反向恢复", "Pdmax"):
                    # Balance the stable-current bounds away from the left edge;
                    # the measurement interval stays independent of this view.
                    anchor_fraction = RR_POWER_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif (section, name) == ("反向恢复", "Err"):
                    # Err needs the real Vd/Irr crossings plus the post-recovery
                    # quiet band.  Keep the same balanced composition as Pdmax;
                    # this only moves the first-view X axis, never its A/B or
                    # integration result.
                    anchor_fraction = RR_ERR_FOCUS_MIDPOINT_FRACTION
                    prefer_right_room = False
                elif (section, name) == ("反向恢复", "Trr"):
                    # Trr 的默认右优先构图会把 A/B 挤到窗口左边缘。沿用
                    # 通用锚点比例但关闭右优先，让求解器在满足 A/B 和恢复
                    # 尾段可见的前提下取最靠右的位置；只改变 X 轴取景，
                    # 不改变 Trr 的平台、交点、数值或手动卡尺状态。
                    anchor_fraction = RR_TRR_ANCHOR_FRACTION
                    prefer_right_room = False
            else:
                anchor_us = self._switching_focus_anchor_us(section)
        if anchor_us is None:
            self.wave_plot.focus_interval_us(fallback_t0_us, fallback_t1_us)
            return
        self.wave_plot.focus_parameter_window_us(
            anchor_us,
            fallback_t0_us,
            fallback_t1_us,
            anchor_fraction=anchor_fraction,
            prefer_right_room=prefer_right_room,
            composition_anchor_us=composition_anchor_us,
            composition_balance_fraction=composition_balance_fraction,
            minimum_span_us=_extreme_card_minimum_span_us(
                section,
                name,
                fallback_t0_us,
                fallback_t1_us,
            ),
            min_margin_fraction=min_margin_fraction,
            center_required=center_required,
            center_event_us=center_event_us,
        )

    def _recovery_peak_us(self) -> float | None:
        """反向恢复主峰 (IRM) 时刻（µs，定向后取 argmax）。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.metrics.iec_windows import err_recovery_peak_index
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        rr0, rr1 = self.result.segments.reverse_recovery
        completed = self._rr_measurement_window_indices()
        rr_context_i1 = completed[2] if completed is not None else rr1
        ipk = rr0 + err_recovery_peak_index(
            irr[rr0 : rr_context_i1 + 1],
            self.bundle.dt,
        )
        return float(self.bundle.t[ipk]) * 1e6

    def _rr_measurement_window_indices(
        self,
    ) -> tuple[int, int, int, bool] | None:
        """Shared completed RR slope/context window for GUI parameter cards."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.metrics.iec_windows import (
            rr_completed_measurement_window_indices,
            rr_slope_window_indices,
        )

        t = self.bundle.t
        segs = self.result.segments
        on0, on1 = segs.turn_on
        _rr0, rr1 = segs.reverse_recovery
        vd = self.bundle.maybe_get(self.profile.v_diode)
        if vd is None:
            i0, i1 = rr_slope_window_indices(on0, rr1, len(t), self.bundle.dt)
            return i0, i1, rr1, False
        i0, i1, completed = rr_completed_measurement_window_indices(
            on0,
            rr1,
            on1,
            vd,
            len(t),
            self.bundle.dt,
        )
        return i0, i1, i1 if completed else rr1, completed

    def _default_dvdt_on_vce_base_top(
        self, t0_us: float, t1_us: float
    ) -> tuple[float, float] | None:
        """开通 Vce dv/dt：Hb/Ha=跌落后的稳定低平台/跌落前稳定高平台。"""
        context = self._turn_on_dvdt_context(t0_us, t1_us)
        if context is None:
            return None
        return float(context.base_v), float(context.top_v)

    def _default_rr_dvdt_base_top_v(self) -> tuple[float, float] | None:
        """反向恢复 dv/dt：返回数值计算使用的同一组 Vd Base/Top。"""
        context = self._rr_dvdt_context()
        if context is None:
            return None
        return float(context.base_v), float(context.top_v)

    def _turn_on_dvdt_context(
        self, _t0_us: float, _t1_us: float
    ) -> DvdtMeasurementContext | None:
        """与 pipeline 共用的开通 dv/dt 默认测量上下文。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        segs = self.result.segments
        t = self.bundle.t
        vce = self.bundle.get(self.profile.vce)
        ic = bundle_total_current(self.bundle, self.profile)
        top_v = turn_on_vce_top_from_ic_rise(
            ic,
            vce,
            segs.pulse2_on,
            segs.pulse2_off,
            self.bundle.dt,
        )
        row_key = SLOPE_ROW_KEYS.get(("开通", "dv/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_hi, pct_lo = sr.as_fractions() if sr else (0.9, 0.1)
        on0, on1 = segs.turn_on
        return turn_on_dvdt_measurement_context(
            t,
            vce,
            top_v,
            on0,
            on1,
            self.bundle.dt,
            self.cfg,
            pct_hi,
            pct_lo,
            event_end_idx=segs.pulse2_off,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _rr_dvdt_context(self) -> DvdtMeasurementContext | None:
        """与 pipeline 共用的反向恢复 dv/dt 默认测量上下文。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None

        t = self.bundle.t
        vd = self.bundle.get(self.profile.v_diode)
        rr0, rr1 = self.result.segments.reverse_recovery
        completed = self._rr_measurement_window_indices()
        if completed is None:
            return None
        i0, i1, rr_context_i1, _extended = completed
        row_key = SLOPE_ROW_KEYS.get(("反向恢复", "dv/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.1, 0.9)
        return rr_dvdt_measurement_context(
            t,
            vd,
            i0,
            i1,
            self.bundle.dt,
            self.cfg,
            min(pct_a, pct_b),
            max(pct_a, pct_b),
            fallback_i0=rr0,
            fallback_i1=rr_context_i1,
            event_end_idx=self.result.segments.turn_on[1],
            pulse_end_idx=self.result.segments.pulse2_off,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _turn_off_dvdt_context(
        self, t0_us: float, t1_us: float
    ) -> DvdtMeasurementContext | None:
        """与 pipeline 共用的关断 dv/dt 默认测量上下文。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        sr = self._slope_ranges.get(SLOPE_ROW_KEYS.get(("关断过程", "dv/dt"), ""))
        pct_a, pct_b = sr.as_fractions() if sr else (0.1, 0.9)
        segs = self.result.segments
        fall_win = turn_off_ic_fall_window(
            t,
            self.bundle.get(self.profile.vge),
            segs.turn_off[0],
            segs.turn_off[1],
            segs.pulse1_on,
            segs.pulse1_off,
            segs.pulse2_on,
            self.bundle.dt,
            self.cfg,
        )
        rise_start, rise_end = fall_win if fall_win is not None else segs.turn_off
        return turn_off_dvdt_measurement_context(
            t,
            self.bundle.get(self.profile.vce),
            i0,
            i1,
            self.bundle.dt,
            self.cfg,
            pct_a,
            pct_b,
            rise_start=rise_start,
            rise_end=rise_end,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _default_dvdt_base_top_v(
        self, section: str, t0_us: float, t1_us: float
    ) -> tuple[float, float] | None:
        """关断上升沿 dv/dt 一次算 Ha/Hb，避免重复扫描波形。"""
        if section == "开通":
            return self._default_dvdt_on_vce_base_top(t0_us, t1_us)
        if section == "反向恢复":
            return self._default_rr_dvdt_base_top_v()
        if self.bundle is None or self.result is None or section != "关断过程":
            return None
        context = self._turn_off_dvdt_context(t0_us, t1_us)
        if context is None:
            return None
        return context.base_v, context.top_v

    def _default_dvdt_top_v(self, section: str, t0_us: float, t1_us: float) -> float:
        if self.bundle is None or self.result is None:
            return 0.0
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        if section == "关断过程":
            pair = self._default_dvdt_base_top_v(section, t0_us, t1_us)
            if pair is not None:
                return pair[1]
            return 0.0
        if section == "开通":
            pair = self._default_dvdt_on_vce_base_top(t0_us, t1_us)
            if pair is not None:
                return pair[1]
            vce = self.bundle.get(self.profile.vce)
            vdc = self.result.vdc_set if self.result.vdc_set is not None else self.result.vdc
            seg = vce[i0 : i1 + 1]
            return float(np.percentile(seg, 95)) if len(seg) else float(vdc)
        if section == "反向恢复":
            pair = self._default_rr_dvdt_base_top_v()
            if pair is not None:
                return pair[1]
        v_diode = self.bundle.get(self.profile.v_diode)
        seg = np.abs(v_diode[i0 : i1 + 1])
        return float(np.max(seg)) if len(seg) else 0.0

    def _default_dvdt_base_v(self, section: str, t0_us: float, t1_us: float) -> float:
        if self.bundle is None or self.result is None:
            return 0.0
        vdc = float(
            self.result.vdc_set if self.result.vdc_set is not None else self.result.vdc
        )
        if section == "反向恢复":
            return 0.0
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        vce = self.bundle.get(self.profile.vce)
        seg = vce[i0 : i1 + 1]
        if len(seg) == 0:
            return vdc if section == "关断过程" else vdc
        if section == "关断过程":
            pair = self._default_dvdt_base_top_v(section, t0_us, t1_us)
            if pair is not None:
                return pair[0]
            return float(np.min(seg)) if len(seg) else vdc
        if section == "开通":
            pair = self._default_dvdt_on_vce_base_top(t0_us, t1_us)
            if pair is not None:
                return pair[0]
        return float(np.min(seg)) if len(seg) else vdc

    def _dvdt_edge(self, section: str) -> str:
        return "rise" if section in ("关断过程", "反向恢复") else "fall"

    def _compute_dvdt_base_top(
        self,
        section: str,
        search_t0_us: float,
        search_t1_us: float,
        top_v: float,
        base_v: float,
    ) -> DvdtCrossingResult:
        if self.bundle is None or self.result is None:
            return DvdtCrossingResult(0.0, None, None, 0.0, 0.0)
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(search_t0_us, search_t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(search_t0_us, search_t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 2, min(i1, len(t) - 1))
        row_key = SLOPE_ROW_KEYS.get((section, "dv/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.1, 0.9)
        edge = self._dvdt_edge(section)
        if edge == "fall":
            pct_a, pct_b = max(pct_a, pct_b), min(pct_a, pct_b)
        else:
            pct_a, pct_b = min(pct_a, pct_b), max(pct_a, pct_b)
        use_abs = section == "反向恢复"
        if section == "反向恢复":
            y = self.bundle.get(self.profile.v_diode)
        else:
            y = self.bundle.get(self.profile.vce)
        if sr and sr.is_auto_max:
            return auto_dvdt_between_base_top(
                t,
                y,
                i0,
                i1,
                float(base_v),
                float(top_v),
                edge,
                use_abs=use_abs,
            )
        return dvdt_between_base_top(
            t,
            y,
            i0,
            i1,
            float(base_v),
            float(top_v),
            pct_a,
            pct_b,
            edge,
            use_abs=use_abs,
        )

    def _apply_dvdt_result(
        self,
        section: str,
        res: DvdtCrossingResult,
        top_v: float,
        base_v: float,
        search_t0_us: float,
        search_t1_us: float,
    ) -> None:
        if self.result is None:
            return
        val = float(res.dvdt)
        row_key = SLOPE_ROW_KEYS.get((section, "dv/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        range_disp = slope_range_result_label(sr, res) if sr else ""
        if section == "关断过程":
            self.result.turn_off.dvdt = val
            self.result.turn_off.dvdt_range = range_disp
            self.result_table.set_metric_value("关断过程", "dv/dt", val)
        elif section == "开通":
            self.result.turn_on.dvdt = val
            self.result.turn_on.dvdt_range = range_disp
            self.result_table.set_metric_value("开通", "dv/dt", val)
        else:
            self.result.reverse_recovery.dvdt_max = val
            self.result.reverse_recovery.dvdt_range = range_disp
            self.result_table.set_metric_value("反向恢复", "dv/dt", val)
        self.result_table.set_range_text(section, "dv/dt", range_disp)
        ta_us = res.t_pct_a_s * 1e6 if res.t_pct_a_s is not None else None
        tb_us = res.t_pct_b_s * 1e6 if res.t_pct_b_s is not None else None
        ab_msg = (
            f"A={ta_us:.3f}µs B={tb_us:.3f}µs"
            if ta_us is not None and tb_us is not None
            else "A/B 未找到穿越"
        )
        self.statusBar().showMessage(
            f"{section}-dv/dt: Ha(Top)={top_v:.2f}V Hb(Base)={base_v:.2f}V, "
            f"段窗[{min(search_t0_us, search_t1_us):.3f},"
            f"{max(search_t0_us, search_t1_us):.3f}]µs, "
            f"{range_disp}, {ab_msg}, 值={val:.3f} V/ns"
        )

    def _enable_dvdt_interaction(self, section: str) -> None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        interval = self._parameter_interval_us(section, "dv/dt")
        if interval is None:
            return
        key = (section, "dv/dt")
        self._active_slope_param = key
        search_t0, search_t1 = interval
        restored = self._manual_dvdt.get(key)
        default_context: DvdtMeasurementContext | None = None
        if restored is not None:
            search_t0, search_t1, top_v, base_v = restored
        else:
            default_context = self._extracted_dvdt_context(section)
        if restored is None and section == "关断过程":
            if default_context is None:
                default_context = self._turn_off_dvdt_context(search_t0, search_t1)
            if default_context is not None:
                base_v = default_context.base_v
                top_v = default_context.top_v
            else:
                top_v = self._default_dvdt_top_v(section, search_t0, search_t1)
                base_v = self._default_dvdt_base_v(section, search_t0, search_t1)
        elif restored is None and section == "反向恢复":
            if default_context is None:
                default_context = self._rr_dvdt_context()
            if default_context is not None:
                base_v = default_context.base_v
                top_v = default_context.top_v
            else:
                top_v = self._default_dvdt_top_v(section, search_t0, search_t1)
                base_v = self._default_dvdt_base_v(section, search_t0, search_t1)
        elif restored is None and section == "开通":
            if default_context is None:
                default_context = self._turn_on_dvdt_context(search_t0, search_t1)
            if default_context is not None:
                base_v = default_context.base_v
                top_v = default_context.top_v
            else:
                top_v = self._default_dvdt_top_v(section, search_t0, search_t1)
                base_v = self._default_dvdt_base_v(section, search_t0, search_t1)
        elif restored is None:
            top_v = self._default_dvdt_top_v(section, search_t0, search_t1)
            base_v = self._default_dvdt_base_v(section, search_t0, search_t1)
        channel = self._dvdt_channel(section)

        def _on_dvdt_voltages_changed(top_v_live: float, base_v_live: float) -> None:
            t0 = min(search_t0, search_t1)
            t1 = max(search_t0, search_t1)
            self._touch_manual_waveform_source()
            self._manual_dvdt[key] = (t0, t1, float(top_v_live), float(base_v_live))
            res = self._compute_dvdt_base_top(
                section, t0, t1, top_v_live, base_v_live
            )
            if res.t_pct_a_s is not None and res.t_pct_b_s is not None:
                ta_us = res.t_pct_a_s * 1e6
                tb_us = res.t_pct_b_s * 1e6
                self.wave_plot.apply_dvdt_ab_times(
                    ta_us,
                    tb_us,
                    refresh_readout=False,
                )
            else:
                self.wave_plot.invalidate_dvdt_ab_times(
                    refresh_readout=False
                )
            self._apply_dvdt_result(section, res, top_v_live, base_v_live, t0, t1)

        self.wave_plot.enable_dvdt_interaction(
            search_t0,
            search_t1,
            top_v,
            base_v,
            channel,
            _on_dvdt_voltages_changed,
            mode="dvdt",
        )
        res0 = (
            default_context.crossing
            if default_context is not None
            else self._compute_dvdt_base_top(
                section, search_t0, search_t1, top_v, base_v
            )
        )
        if res0.t_pct_a_s is not None and res0.t_pct_b_s is not None:
            ta_us = res0.t_pct_a_s * 1e6
            tb_us = res0.t_pct_b_s * 1e6
            self.wave_plot.apply_dvdt_ab_times(ta_us, tb_us)
        if res0.t_pct_a_s is not None and res0.t_pct_b_s is not None:
            # A hand-adjusted dv/dt should keep the user's current local view
            # only while that view still contains this parameter's A/B.  If a
            # different card moved the X window, restoring just the cursor
            # state leaves all four cursor lines off-screen and makes the
            # parameter appear to have no cursor information.
            if (
                restored is None
                or not self.wave_plot.current_local_x_window_contains_us(
                    ta_us,
                    tb_us,
                )
            ):
                self._focus_switching_local_view(
                    section, ta_us, tb_us, name="dv/dt"
                )
        elif (
            restored is None
            or not self.wave_plot.current_local_x_window_contains_us(
                search_t0,
                search_t1,
            )
        ):
            self._focus_switching_local_view(
                section, search_t0, search_t1, name="dv/dt"
            )
        if restored is not None:
            self._apply_dvdt_result(section, res0, top_v, base_v, search_t0, search_t1)
        else:
            self._show_stored_metric_status(section, "dv/dt")

    def _didt_channel(self, section: str) -> str:
        return "irr" if section == "反向恢复" else "ic"

    def _rr_didt_mode_tag(self, section: str) -> str:
        if section != "反向恢复":
            return "generic"
        row_key = SLOPE_ROW_KEYS.get((section, "di/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        if sr and sr.ic_reference == "if_irm":
            return "if_irm"
        if section == "反向恢复":
            return "idm"
        return "generic"

    def _restore_manual_didt(
        self, key: tuple[str, str], mode_tag: str
    ) -> tuple[float, float, float, float, float | None] | None:
        """恢复手调 di/dt 光标；算法模式不一致则丢弃（避免 if_irm 污染 idm）。"""
        restored = self._manual_didt.get(key)
        if restored is None:
            return None
        saved_tag = (
            str(restored[-1])
            if len(restored) >= 5
            and str(restored[-1]) in {"generic", "idm", "if_irm"}
            else ""
        )
        if saved_tag and saved_tag != mode_tag:
            return None
        if len(restored) >= 6:
            t0, t1, top_a, base_a = restored[:4]
            zero_a = restored[4] if mode_tag == "if_irm" else None
            return t0, t1, top_a, base_a, zero_a
        if len(restored) >= 5 and mode_tag == "if_irm":
            return None
        if len(restored) >= 4:
            if mode_tag == "if_irm":
                return None
            t0, t1, top_a, base_a = restored[:4]
            return t0, t1, top_a, base_a, None
        return None

    def _saved_didt_slope_state(
        self, section: str
    ) -> tuple[float, float, float | None] | None:
        """再次点击 di/dt 时优先用波形上当前 Ha/Hb。"""
        key = (section, "di/dt")
        channel = self._didt_channel(section)
        # Turn-off and turn-on both use logical Ic.  Channel equality alone
        # cannot prove that the visible Ha/Hb belong to this parameter.
        if self.__dict__.get("_active_slope_param") == key:
            live = self.wave_plot.read_didt_slope_state(channel)
            if live is not None:
                return live
        mode_tag = self._rr_didt_mode_tag(section)
        manual = self._restore_manual_didt(key, mode_tag)
        if manual is None:
            return None
        _t0, _t1, top_a, base_a, zero_a = manual
        return top_a, base_a, zero_a

    def _save_manual_didt(
        self,
        key: tuple[str, str],
        mode_tag: str,
        t0: float,
        t1: float,
        top_a: float,
        base_a: float,
        zero_a: float | None = None,
    ) -> None:
        self._touch_manual_waveform_source()
        if mode_tag == "if_irm":
            self._manual_didt[key] = (
                float(t0),
                float(t1),
                float(top_a),
                float(base_a),
                float(zero_a if zero_a is not None else 0.0),
                mode_tag,
            )
        else:
            self._manual_didt[key] = (
                float(t0),
                float(t1),
                float(top_a),
                float(base_a),
                mode_tag,
            )

    def _rr_didt_use_zero_ref(self, section: str) -> bool:
        return self._rr_didt_mode_tag(section) == "if_irm"

    @staticmethod
    def _rr_irm_plateau_level(
        seg: np.ndarray, ipk_irm: int, ipk_if: int,
    ) -> float:
        """IRM 负向平台中线（略高于单点谷底，贴合示波器底部绿线）。"""
        seg = np.asarray(seg, dtype=np.float64)
        if ipk_irm >= ipk_if:
            return float(np.min(seg))
        span = max(8, ipk_if - ipk_irm)
        pl_w = max(12, int(0.35 * span))
        lo = max(0, ipk_irm - pl_w // 6)
        hi = min(len(seg), ipk_irm + pl_w)
        plateau = seg[lo:hi]
        if len(plateau) < 3:
            return float(seg[ipk_irm])
        thr = float(np.percentile(plateau, 10))
        low = plateau[plateau <= thr]
        if len(low) >= 3:
            return float(np.median(low))
        return float(np.percentile(plateau, 10))

    def _default_rr_didt_ha_hb(self, seg: np.ndarray, mode_tag: str) -> tuple[float, float]:
        """
        反向恢复 di/dt 默认 Ha/Hb 电平（物理电流 A）。
        idm：Ha=恢复尾 Base，Hb=换流前带符号 IDM 平台（与探头极性无关）。
        if_irm：Ha=换流前 IF 平台，Hb=反向恢复 IRM 峰。

        正常加载路径会复用 ``RrDidtMeasurementContext``；这里仍须保持
        同一语义，避免轻量调用或上下文不可用时把 negative-first 的
        Ha/Hb 对调。
        """
        seg = np.asarray(seg, dtype=np.float64)
        if len(seg) < 8:
            return 0.0, 0.0
        from dpt_extractor.metrics.slopes import _rr_default_signed_levels

        dt = float(getattr(getattr(self, "bundle", None), "dt", 0.0) or 0.0)
        forward, base, reverse, _zero, _polarity = _rr_default_signed_levels(
            seg,
            dt if dt > 0.0 else 1e-9,
        )
        if mode_tag == "if_irm":
            return float(forward), float(reverse)
        return float(base), float(forward)

    def _default_didt_zero_a(self, section: str, t0_us: float, t1_us: float) -> float:
        if self.bundle is None or section != "反向恢复":
            return 0.0
        context = self._rr_didt_context(t0_us, t1_us)
        if context is not None and context.zero_a is not None:
            return float(context.zero_a)
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        seg = irr[i0 : i1 + 1]
        if len(seg) == 0:
            return 0.0
        ipk_if = int(np.argmax(seg))
        # IF 峰后振铃平息段中位数：作 50%IF→50%IRM 的 H0 零基准（贴近示波器 0 值中线）
        tail = seg[ipk_if + 1 :]
        if len(tail) < 8:
            tail = seg[max(0, ipk_if - 4) :]
        skip = max(8, int(0.10 * len(tail)))
        rest = tail[skip:] if len(tail) > skip + 8 else tail
        n = max(8, int(0.22 * len(rest)))
        settled = rest[-n:] if len(rest) >= n else rest
        if len(settled) == 0:
            return 0.0
        return float(np.median(settled))

    def _turn_off_didt_context(
        self, t0_us: float, t1_us: float
    ) -> DidtMeasurementContext | None:
        """与 pipeline 共用的关断 di/dt 默认测量上下文。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        t = self.bundle.t
        segs = self.result.segments
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        fall_win = turn_off_ic_fall_window(
            t,
            self.bundle.get(self.profile.vge),
            segs.turn_off[0],
            segs.turn_off[1],
            segs.pulse1_on,
            segs.pulse1_off,
            segs.pulse2_on,
            self.bundle.dt,
            self.cfg,
        )
        fall_start, fall_end = fall_win if fall_win is not None else segs.turn_off
        row_key = SLOPE_ROW_KEYS.get(("关断过程", "di/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.9, 0.1)
        edge = sr.ic_direction if sr else "fall"
        return turn_off_didt_measurement_context(
            t,
            bundle_total_current(self.bundle, self.profile),
            i0,
            i1,
            segs.pulse1_on,
            segs.pulse1_off,
            fall_start,
            fall_end,
            self.bundle.dt,
            self.cfg,
            pct_a,
            pct_b,
            edge=edge,
            next_pulse_on=segs.next_pulse_on,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _turn_on_didt_context(
        self,
        t0_us: float,
        t1_us: float,
        *,
        top_override: float | None = None,
        base_override: float | None = None,
    ) -> DidtMeasurementContext | None:
        """与 pipeline 共用的开通 di/dt 默认/手调测量上下文。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        t = self.bundle.t
        segs = self.result.segments
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        row_key = SLOPE_ROW_KEYS.get(("开通", "di/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.1, 0.9)
        edge = sr.ic_direction if sr else "rise"
        return turn_on_didt_measurement_context(
            t,
            bundle_total_current(self.bundle, self.profile),
            i0,
            i1,
            self.bundle.dt,
            pct_a,
            pct_b,
            edge=edge,
            base_override=base_override,
            top_override=top_override,
            event_end_idx=segs.pulse2_off,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _rr_didt_context(
        self, t0_us: float, t1_us: float
    ) -> RrDidtMeasurementContext | None:
        """与 pipeline 共用的反向恢复 di/dt 默认测量上下文。"""
        # Some calculation-only callers construct a lightweight instance via
        # ``__new__`` without running QMainWindow.__init__.  Read the Python
        # state directly so those legacy helpers can cleanly fall back instead
        # of entering PyQt's uninitialised QObject attribute lookup.
        state = self.__dict__
        bundle = state.get("bundle")
        result = state.get("result")
        profile = state.get("profile")
        cfg = state.get("cfg")
        if (
            bundle is None
            or result is None
            or result.segments is None
            or profile is None
            or cfg is None
        ):
            return None
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        t = bundle.t
        rr0, rr1 = result.segments.reverse_recovery
        completed = self._rr_measurement_window_indices()
        if completed is None:
            return None
        i0, i1, rr_context_i1, _extended = completed
        row_key = SLOPE_ROW_KEYS.get(("反向恢复", "di/dt"))
        slope_ranges = state.get("_slope_ranges")
        if not isinstance(slope_ranges, dict):
            slope_ranges = getattr(cfg, "slope_ranges", {})
        sr = slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.9, 0.1)
        measure = (
            sr.ic_reference
            if sr and sr.ic_reference in {"idm", "if_irm"}
            else "idm"
        )
        irr = bundle_reverse_recovery_current(bundle, profile)
        return rr_didt_measurement_context(
            t,
            irr,
            i0,
            i1,
            bundle.dt,
            cfg,
            pct_a,
            pct_b,
            measure=measure,
            rr_i0=rr0,
            rr_i1=rr_context_i1,
            fallback_i0=rr0,
            fallback_i1=rr_context_i1,
            auto_max=bool(sr and sr.is_auto_max),
        )

    def _extracted_didt_context(
        self, section: str
    ) -> DidtMeasurementContext | RrDidtMeasurementContext | None:
        """Return the canonical context carried by the current extraction.

        A parameter click must not synchronously repeat the waveform-wide
        platform search that already produced ``self.result``.  The result
        object is replaced on every range, mapping, polarity or pulse-pair
        recalculation, so its context has the same ownership boundary as the
        published value.  The label/value checks below fail closed for legacy
        or manually assembled results whose context does not match the active
        slope definition.
        """

        result = self.result
        if result is None:
            return None
        key = (section, "di/dt")
        context = result.didt_contexts.get(key)
        expected_type = (
            RrDidtMeasurementContext
            if section == "反向恢复"
            else DidtMeasurementContext
        )
        if not isinstance(context, expected_type):
            return None

        row_key = SLOPE_ROW_KEYS.get(key)
        slope_range = self._slope_ranges.get(row_key) if row_key else None
        if slope_range is None:
            return None
        expected_range = slope_range_result_label(slope_range, context.crossing)
        stored_range = (
            result.turn_off.didt_range
            if section == "关断过程"
            else result.turn_on.didt_range
            if section == "开通"
            else result.reverse_recovery.didt_range
        )
        if expected_range != stored_range:
            return None

        # A hand-adjusted card legitimately differs from the automatic context
        # and will recompute from its saved Ha/Hb below.  Without such a manual
        # owner, require exact agreement with the published automatic result.
        if key not in self._manual_didt:
            stored_value = (
                result.turn_off.didt
                if section == "关断过程"
                else result.turn_on.didt
                if section == "开通"
                else result.reverse_recovery.didt_irr
            )
            if not np.isclose(
                float(context.crossing.didt),
                float(stored_value),
                rtol=1e-12,
                atol=1e-12,
            ):
                return None
        return context

    def _extracted_dvdt_context(self, section: str) -> DvdtMeasurementContext | None:
        """Return the extraction-owned dv/dt context for a default click."""

        result = self.result
        if result is None:
            return None
        key = (section, "dv/dt")
        context = result.dvdt_contexts.get(key)
        if not isinstance(context, DvdtMeasurementContext):
            return None
        row_key = SLOPE_ROW_KEYS.get(key)
        slope_range = self._slope_ranges.get(row_key) if row_key else None
        if slope_range is None:
            return None
        expected_range = slope_range_result_label(slope_range, context.crossing)
        stored_range = (
            result.turn_off.dvdt_range
            if section == "关断过程"
            else result.turn_on.dvdt_range
            if section == "开通"
            else result.reverse_recovery.dvdt_range
        )
        if expected_range != stored_range:
            return None
        if key not in self._manual_dvdt:
            stored_value = (
                result.turn_off.dvdt
                if section == "关断过程"
                else result.turn_on.dvdt
                if section == "开通"
                else result.reverse_recovery.dvdt_max
            )
            if not np.isclose(
                float(context.crossing.dvdt),
                float(stored_value),
                rtol=1e-12,
                atol=1e-12,
            ):
                return None
        return context

    def _extracted_energy_context(self, section: str) -> EnergyLossMarkers | None:
        """Return the canonical automatic loss-window markers."""

        result = self.result
        if result is None:
            return None
        name = {
            "关断过程": "Eoff",
            "开通": "Eon",
            "反向恢复": "Err",
        }.get(section)
        if name is None:
            return None
        context = result.energy_contexts.get((section, name))
        return context if isinstance(context, EnergyLossMarkers) else None

    def _default_didt_top_a(self, section: str, t0_us: float, t1_us: float) -> float:
        if self.bundle is None or self.result is None:
            return 0.0
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        if section == "关断过程":
            context = self._turn_off_didt_context(t0_us, t1_us)
            return float(context.top_a) if context is not None else 0.0
        if section == "开通":
            context = self._turn_on_didt_context(t0_us, t1_us)
            return float(context.top_a) if context is not None else 0.0
        if section == "反向恢复":
            context = self._rr_didt_context(t0_us, t1_us)
            if context is not None:
                if self._rr_didt_mode_tag(section) == "if_irm":
                    return float(context.forward_a)
                # IDM display semantics: Ha is the recovery-tail zero/base.
                return float(context.base_a)
            from dpt_extractor.models.waveform import bundle_reverse_recovery_current

            irr = bundle_reverse_recovery_current(self.bundle, self.profile)
            # Ha=恢复前正向导通电流平台 (max+min)/2（主峰前 ~200–600ns 窗，贴真实波形）
            pk_us = self._recovery_peak_us()
            if pk_us is not None:
                ha_w = self._window_mid(irr, pk_us - 0.6, pk_us - 0.2)
                if ha_w is not None:
                    return float(ha_w)
            seg = irr[i0 : i1 + 1]
            if len(seg) == 0:
                return 0.0
            mode = self._rr_didt_mode_tag(section)
            ha, _hb = self._default_rr_didt_ha_hb(seg, mode)
            return ha
        return 0.0

    def _default_didt_base_a(self, section: str, t0_us: float, t1_us: float) -> float:
        if self.bundle is None or self.result is None:
            return 0.0
        if section == "反向恢复":
            context = self._rr_didt_context(t0_us, t1_us)
            if context is not None:
                if self._rr_didt_mode_tag(section) == "if_irm":
                    return float(context.reverse_a)
                # IDM display semantics: Hb is the signed forward IDM level.
                return float(context.forward_a)
            t = self.bundle.t
            i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
            i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
            i0 = max(0, min(i0, len(t) - 1))
            i1 = max(i0 + 1, min(i1, len(t) - 1))
            from dpt_extractor.models.waveform import bundle_reverse_recovery_current

            irr = bundle_reverse_recovery_current(self.bundle, self.profile)
            seg = irr[i0 : i1 + 1]
            if len(seg) == 0:
                return 0.0
            mode = self._rr_didt_mode_tag(section)
            _ha, hb = self._default_rr_didt_ha_hb(seg, mode)
            return hb
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        if section == "开通":
            context = self._turn_on_didt_context(t0_us, t1_us)
            return float(context.base_a) if context is not None else 0.0
        from dpt_extractor.models.waveform import bundle_total_current
        ic = bundle_total_current(self.bundle, self.profile)
        if section == "关断过程":
            context = self._turn_off_didt_context(t0_us, t1_us)
            return float(context.base_a) if context is not None else 0.0
        seg = ic[i0 : i1 + 1].astype(np.float64)
        return float(np.min(np.abs(seg))) if len(seg) else 0.0

    def _compute_didt_base_top(
        self,
        section: str,
        search_t0_us: float,
        search_t1_us: float,
        top_a: float,
        base_a: float,
        zero_a: float | None = None,
        *,
        rr_prepared: RrDidtPreparedSeries | None = None,
    ) -> DidtCrossingResult:
        if self.bundle is None or self.result is None:
            return DidtCrossingResult(0.0, None, None, 0.0, 0.0)
        t = self.bundle.t
        i0 = int(np.searchsorted(t, min(search_t0_us, search_t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(search_t0_us, search_t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 2, min(i1, len(t) - 1))
        row_key = SLOPE_ROW_KEYS.get((section, "di/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        pct_a, pct_b = sr.as_fractions() if sr else (0.9, 0.1)
        edge = sr.ic_direction if sr else ("fall" if pct_a > pct_b else "rise")
        if section == "关断过程":
            pct_a, pct_b = max(pct_a, pct_b), min(pct_a, pct_b)
            edge = "fall"
        if section == "反向恢复":
            if sr and sr.is_auto_max:
                # IDM horizontal semantics are Ha=tail base, Hb=signed IDM.
                forward_a = float(base_a)
                idm_base_a = float(top_a)
                if rr_prepared is not None:
                    return auto_rr_didt_between_prepared_levels(
                        rr_prepared,
                        forward_a=forward_a,
                        base_a=idm_base_a,
                    )
                from dpt_extractor.models.waveform import (
                    bundle_reverse_recovery_current,
                )

                wave_plot = self.__dict__.get("wave_plot")
                y = (
                    wave_plot.logical_reverse_recovery_current(
                        self.bundle, self.profile
                    )
                    if wave_plot is not None
                    else None
                )
                if y is None:
                    y = bundle_reverse_recovery_current(
                        self.bundle, self.profile
                    )
                return auto_rr_didt_between_levels(
                    t,
                    y,
                    i0,
                    i1,
                    forward_a=forward_a,
                    base_a=idm_base_a,
                )
            measure = "idm"
            if sr and sr.ic_reference == "if_irm":
                measure = "if_irm"
            elif sr and sr.ic_reference == "idm":
                measure = "idm"
            if measure == "if_irm":
                forward_a = float(top_a)
                base_or_reverse_a = float(base_a)
            else:
                # IDM horizontal semantics are Ha=tail base, Hb=signed IDM.
                forward_a = float(base_a)
                base_or_reverse_a = float(top_a)
            if rr_prepared is not None:
                return rr_didt_between_prepared_levels(
                    rr_prepared,
                    pct_a,
                    pct_b,
                    measure=measure,
                    forward_a=forward_a,
                    base_or_reverse_a=base_or_reverse_a,
                    zero_a=None if zero_a is None else float(zero_a),
                )
            from dpt_extractor.models.waveform import bundle_reverse_recovery_current

            wave_plot = self.__dict__.get("wave_plot")
            y = (
                wave_plot.logical_reverse_recovery_current(self.bundle, self.profile)
                if wave_plot is not None
                else None
            )
            if y is None:
                y = bundle_reverse_recovery_current(self.bundle, self.profile)
            return rr_didt_between_levels(
                t,
                y,
                i0,
                i1,
                pct_a,
                pct_b,
                measure=measure,
                forward_a=forward_a,
                base_or_reverse_a=base_or_reverse_a,
                zero_a=None if zero_a is None else float(zero_a),
            )
        if section == "开通":
            context = self._turn_on_didt_context(
                search_t0_us,
                search_t1_us,
                top_override=float(top_a),
                base_override=float(base_a),
            )
            if context is not None:
                return context.crossing
            return DidtCrossingResult(0.0, None, None, 0.0, 0.0)
        from dpt_extractor.models.waveform import bundle_total_current

        y = bundle_total_current(self.bundle, self.profile)
        if sr and sr.is_auto_max:
            return auto_didt_between_base_top(
                t,
                y,
                i0,
                i1,
                float(base_a),
                float(top_a),
                "fall",
                use_abs=False,
            )
        return didt_between_base_top(
            t,
            y,
            i0,
            i1,
            float(base_a),
            float(top_a),
            pct_a,
            pct_b,
            edge,
            use_abs=section != "关断过程",
        )

    def _prepare_rr_didt_cursor_series(
        self,
        search_t0_us: float,
        search_t1_us: float,
    ) -> RrDidtPreparedSeries | None:
        """Freeze RR preprocessing once for one horizontal-cursor session."""

        if self.bundle is None:
            return None
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        t = self.bundle.t
        if len(t) < 2:
            return None
        i0 = int(
            np.searchsorted(
                t, min(search_t0_us, search_t1_us) * 1e-6, side="left"
            )
        )
        i1 = int(
            np.searchsorted(
                t, max(search_t0_us, search_t1_us) * 1e-6, side="left"
            )
        )
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 2, min(i1, len(t) - 1))
        wave_plot = self.__dict__.get("wave_plot")
        y = (
            wave_plot.logical_reverse_recovery_current(self.bundle, self.profile)
            if wave_plot is not None
            else None
        )
        if y is None:
            y = bundle_reverse_recovery_current(self.bundle, self.profile)
        # Keep even an invalid prepared result.  Its fail-closed zero crossing
        # is deterministic, and caching it prevents a malformed long record
        # from repeating the same rejected full-record repair on every event.
        return prepare_rr_didt_series(t, y, i0, i1)

    def _apply_didt_result(
        self,
        section: str,
        res: DidtCrossingResult,
        top_a: float,
        base_a: float,
        search_t0_us: float,
        search_t1_us: float,
        zero_a: float | None = None,
    ) -> None:
        if self.result is None:
            return
        val = float(res.didt) if np.isfinite(float(res.didt)) else 0.0
        available = (
            res.t_pct_a_s is not None
            and res.t_pct_b_s is not None
            and np.isfinite(float(res.t_pct_a_s))
            and np.isfinite(float(res.t_pct_b_s))
            and val > 1e-9
        )
        metric_key = (section, "di/dt")
        if available:
            self.result.unavailable_metrics.discard(metric_key)
        else:
            self.result.unavailable_metrics.add(metric_key)
            val = 0.0
        self.result_table.set_metric_unavailable(section, "di/dt", not available)
        row_key = SLOPE_ROW_KEYS.get((section, "di/dt"))
        sr = self._slope_ranges.get(row_key) if row_key else None
        is_if_irm = bool(sr and sr.ic_reference == "if_irm")
        range_disp = slope_range_result_label(sr, res) if sr else ""
        if section == "关断过程":
            self.result.turn_off.didt = val
            self.result.turn_off.didt_range = range_disp
            self.result_table.set_metric_value(
                "关断过程", "di/dt", val if available else None
            )
            self._sync_ls_off(res)
        elif section == "开通":
            self.result.turn_on.didt = val
            self.result.turn_on.didt_range = range_disp
            self.result_table.set_metric_value(
                "开通", "di/dt", val if available else None
            )
            self._sync_ls_on(res)
        else:
            self.result.reverse_recovery.didt_irr = val
            self.result.reverse_recovery.didt_range = range_disp
            self.result_table.set_metric_value(
                "反向恢复", "di/dt", val if available else None
            )
        self.result_table.set_range_text(section, "di/dt", range_disp)
        ta_us = res.t_pct_a_s * 1e6 if res.t_pct_a_s is not None else None
        tb_us = res.t_pct_b_s * 1e6 if res.t_pct_b_s is not None else None
        if section == "反向恢复" and ta_us is not None and tb_us is not None:
            t_left = min(ta_us, tb_us)
            t_right = max(ta_us, tb_us)
            is_if_irm = sr and sr.ic_reference == "if_irm"
            if is_if_irm:
                ab_msg = (
                    f"50%IF={ta_us:.3f}µs 50%IRM={tb_us:.3f}µs "
                    f"thIF={res.th_a:.2f}A thIRM={res.th_b:.2f}A"
                )
            else:
                if ta_us <= tb_us:
                    display_th_a, display_th_b = res.th_a, res.th_b
                else:
                    # The oscilloscope cards always name the physical left
                    # cursor A and right cursor B.  Preserve the configured
                    # start/end semantics in the measurement result, but keep
                    # the status thresholds paired with the visible cursors
                    # when a custom percentage range is entered in reverse.
                    display_th_a, display_th_b = res.th_b, res.th_a
                ab_msg = (
                    f"A={t_left:.3f}µs B={t_right:.3f}µs "
                    f"thA={display_th_a:.2f}A thB={display_th_b:.2f}A"
                )
        else:
            ab_msg = (
                f"A={ta_us:.3f}µs B={tb_us:.3f}µs"
                if ta_us is not None and tb_us is not None
                else "A/B 未找到穿越"
            )
        if section == "反向恢复":
            irm = res.irm if res.irm is not None else 0.0
            idm = res.idm if res.idm is not None else 0.0
            mode = range_disp
            zero_msg = f" H0={zero_a:.2f}A" if zero_a is not None else ""
            id_vals = (
                f"IF={idm:.2f}A IRM={irm:.2f}A"
                if is_if_irm
                else f"IDM={idm:.2f}A IRM={irm:.2f}A"
            )
            self.statusBar().showMessage(
                f"{section}-di/dt: Ha={top_a:.2f}A Hb={base_a:.2f}A{zero_msg} "
                f"(识别 {id_vals}), "
                f"段窗[{min(search_t0_us, search_t1_us):.3f},"
                f"{max(search_t0_us, search_t1_us):.3f}]µs, "
                f"{mode}, {ab_msg}, 值={val:.3f} A/ns"
            )
        else:
            self.statusBar().showMessage(
                f"{section}-di/dt: Ha(Top)={top_a:.2f}A Hb(Base)={base_a:.2f}A, "
                f"段窗[{min(search_t0_us, search_t1_us):.3f},"
                f"{max(search_t0_us, search_t1_us):.3f}]µs, "
                f"{range_disp}, {ab_msg}, 值={val:.3f} A/ns"
            )

    def _enable_didt_interaction(self, section: str) -> None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        interval = self._parameter_interval_us(section, "di/dt")
        if interval is None:
            return
        key = (section, "di/dt")
        search_t0, search_t1 = interval
        mode_tag = self._rr_didt_mode_tag(section)
        use_zero = mode_tag == "if_irm"
        default_context: DidtMeasurementContext | RrDidtMeasurementContext | None
        default_context = self._extracted_didt_context(section)
        if default_context is None:
            if section == "关断过程":
                default_context = self._turn_off_didt_context(search_t0, search_t1)
            elif section == "开通":
                default_context = self._turn_on_didt_context(search_t0, search_t1)
            elif section == "反向恢复":
                default_context = self._rr_didt_context(search_t0, search_t1)
        if isinstance(default_context, RrDidtMeasurementContext):
            if use_zero:
                auto_top = default_context.forward_a
                auto_base = default_context.reverse_a
                auto_zero = default_context.zero_a
            else:
                auto_top = default_context.base_a
                auto_base = default_context.forward_a
                auto_zero = None
        else:
            auto_top = (
                default_context.top_a
                if default_context is not None
                else self._default_didt_top_a(section, search_t0, search_t1)
            )
            auto_base = (
                default_context.base_a
                if default_context is not None
                else self._default_didt_base_a(section, search_t0, search_t1)
            )
            auto_zero = (
                self._default_didt_zero_a(section, search_t0, search_t1)
                if use_zero
                else None
            )
        manual = self._restore_manual_didt(key, mode_tag)
        saved_levels = self._saved_didt_slope_state(section)
        self._active_slope_param = key
        if manual is not None:
            search_t0, search_t1, top_a, base_a, zero_a = manual
        else:
            top_a, base_a = auto_top, auto_base
            zero_a = auto_zero
        if saved_levels is not None:
            top_a, base_a, z = saved_levels
            if use_zero and z is not None:
                zero_a = z
            elif not use_zero:
                zero_a = None
        channel = self._didt_channel(section)
        # Ha/Hb movement changes only the selected levels.  Repairing the time
        # axis, finite samples and spike-guarded extrema is independent of
        # those levels, so freeze it once per interaction session.  Each event
        # still performs its exact raw-sample crossing calculation immediately.
        rr_prepared = (
            self._prepare_rr_didt_cursor_series(search_t0, search_t1)
            if section == "反向恢复"
            else None
        )

        def _on_didt_currents_changed(
            top_a_live: float, base_a_live: float, zero_a_live: float | None = None
        ) -> None:
            t0 = min(search_t0, search_t1)
            t1 = max(search_t0, search_t1)
            zero_live = zero_a_live if use_zero else None
            self._save_manual_didt(
                key,
                mode_tag,
                t0,
                t1,
                top_a_live,
                base_a_live,
                zero_live,
            )
            res = self._compute_didt_base_top(
                section,
                t0,
                t1,
                top_a_live,
                base_a_live,
                zero_live,
                rr_prepared=rr_prepared,
            )
            if res.t_pct_a_s is not None and res.t_pct_b_s is not None:
                ta_us = res.t_pct_a_s * 1e6
                tb_us = res.t_pct_b_s * 1e6
                self.wave_plot.apply_dvdt_ab_times(
                    ta_us,
                    tb_us,
                    refresh_readout=False,
                )
            else:
                self.wave_plot.invalidate_dvdt_ab_times(
                    refresh_readout=False
                )
            self._apply_didt_result(
                section, res, top_a_live, base_a_live, t0, t1, zero_live
            )

        self.wave_plot.enable_dvdt_interaction(
            search_t0,
            search_t1,
            top_a,
            base_a,
            channel,
            _on_didt_currents_changed,
            mode="didt",
            zero_v=zero_a if use_zero else None,
        )
        res0 = (
            default_context.crossing
            if default_context is not None
            and manual is None
            and saved_levels is None
            else self._compute_didt_base_top(
                section,
                search_t0,
                search_t1,
                top_a,
                base_a,
                zero_a if use_zero else None,
                rr_prepared=rr_prepared,
            )
        )
        if res0.t_pct_a_s is not None and res0.t_pct_b_s is not None:
            ta_us = res0.t_pct_a_s * 1e6
            tb_us = res0.t_pct_b_s * 1e6
            self.wave_plot.apply_dvdt_ab_times(ta_us, tb_us)
        if manual is None:
            if res0.t_pct_a_s is not None and res0.t_pct_b_s is not None:
                self._focus_switching_local_view(
                    section, ta_us, tb_us, name="di/dt"
                )
            else:
                self._focus_switching_local_view(
                    section, search_t0, search_t1, name="di/dt"
                )
        if manual is not None:
            self._apply_didt_result(
                section,
                res0,
                top_a,
                base_a,
                search_t0,
                search_t1,
                zero_a if use_zero else None,
            )
        else:
            self._show_stored_metric_status(section, "di/dt")

    def _commutation_inductance_context(
        self,
        section: str,
        t_start_s: float | None = None,
        t_end_s: float | None = None,
        *,
        exact_off_interval: bool = False,
    ) -> CommutationInductanceContext | None:
        """Rebuild the Ls-only voltage/current-coincident measurement context."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        t = self.bundle.t
        segs = self.result.segments
        ic = bundle_total_current(self.bundle, self.profile)
        vce = self.bundle.get(self.profile.vce)
        if t_start_s is None or t_end_s is None:
            # Ls uses the same percentage-crossing A/B that already produced
            # the published di/dt value.  Reuse that extraction-owned context
            # instead of repeating a waveform-wide platform search on the GUI
            # thread every time the user clicks Ls_off/Ls_on.  Legacy or
            # lightweight results without a matching context retain the
            # established rebuild fallback below.
            didt_context = self._extracted_didt_context(section)
            if didt_context is None and section == "关断过程":
                i0, i1 = segs.turn_off
                didt_context = self._turn_off_didt_context(
                    float(t[i0]) * 1e6,
                    float(t[i1]) * 1e6,
                )
            elif didt_context is None and section == "开通":
                i0, i1 = segs.turn_on
                didt_context = self._turn_on_didt_context(
                    float(t[i0]) * 1e6,
                    float(t[i1]) * 1e6,
                )
            elif section not in {"关断过程", "开通"}:
                return None
            if didt_context is None:
                return None
            t_start_s = didt_context.crossing.t_pct_a_s
            t_end_s = didt_context.crossing.t_pct_b_s

        if section == "开通":
            vce_top = turn_on_vce_top_from_ic_rise(
                ic,
                vce,
                segs.pulse2_on,
                segs.pulse2_off,
                self.bundle.dt,
            )
            context = turn_on_commutation_inductance(
                t,
                vce,
                ic,
                vce_top,
                t_start_s,
                t_end_s,
            )
            return self._scale_commutation_inductance_context(section, context)
        if section == "关断过程":
            if self.result.single_pulse_mode:
                i0, i1 = segs.turn_off
                blocking_top = turn_off_delta_vce_blocking_top(
                    vce,
                    i0,
                    i1,
                    self.bundle.dt,
                )
            else:
                # Keep the automatic DPT definition used by extract_all(): the
                # canonical inter-pulse bus plateau, independent of a manual
                # DeltaVce horizontal-cursor edit.
                blocking_top = float(self.result.vdc)
            context = turn_off_commutation_inductance(
                t,
                vce,
                ic,
                blocking_top,
                t_start_s,
                t_end_s,
                select_main_support=not exact_off_interval,
            )
            return self._scale_commutation_inductance_context(section, context)
        return None

    def _automatic_delta_vce_for_ls(self, section: str) -> float | None:
        """Return the raw automatic DeltaVce that calibrated the Ls voltage shape."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        vce = self.bundle.get(self.profile.vce)
        segs = self.result.segments
        if section == "开通":
            ic = bundle_total_current(self.bundle, self.profile)
            vce_top = turn_on_vce_top_from_ic_rise(
                ic,
                vce,
                segs.pulse2_on,
                segs.pulse2_off,
                self.bundle.dt,
            )
            i0, i1 = segs.turn_on
            return float(_turn_on_delta_vce(vce, i0, i1, self.bundle.dt, vce_top))
        if section == "关断过程":
            i0, i1 = segs.turn_off
            if i1 <= i0:
                return None
            if self.result.single_pulse_mode:
                blocking_top = turn_off_delta_vce_blocking_top(
                    vce,
                    i0,
                    i1,
                    self.bundle.dt,
                )
            else:
                blocking_top = float(self.result.vdc)
            return float(np.max(vce[i0:i1]) - blocking_top)
        return None

    def _scale_commutation_inductance_context(
        self,
        section: str,
        context: CommutationInductanceContext | None,
    ) -> CommutationInductanceContext | None:
        """Apply a manual DeltaVce amplitude calibration to the raw voltage area."""

        if context is None or self.result is None:
            return context
        automatic_delta = self._automatic_delta_vce_for_ls(section)
        manual_delta = (
            float(self.result.turn_on.delta_vce)
            if section == "开通"
            else float(self.result.turn_off.delta_vce)
        )
        if (
            automatic_delta is None
            or not np.isfinite(automatic_delta)
            or automatic_delta <= 1e-9
            or not np.isfinite(manual_delta)
            or manual_delta <= 0.0
        ):
            return None
        scale = manual_delta / automatic_delta
        return CommutationInductanceContext(
            value_nh=float(context.value_nh * scale),
            t_start_s=context.t_start_s,
            t_end_s=context.t_end_s,
            voltage_area_vs=float(context.voltage_area_vs * scale),
            delta_current_a=context.delta_current_a,
            voltage_reference_v=context.voltage_reference_v,
            support_threshold_v=float(context.support_threshold_v * scale),
        )

    def _enable_commutation_inductance_interaction(
        self,
        section: str,
        name: str,
    ) -> None:
        """Expose the actual Ls integration interval without editing ΔVce/di/dt."""

        self._active_slope_param = None
        if self.bundle is None or self.result is None:
            return
        key = (section, name)
        default_context = self._commutation_inductance_context(section)
        if default_context is None:
            self.result.unavailable_metrics.add(key)
            self.result_table.set_metric_unavailable(*key, True)
            self.wave_plot.clear_parameter_cursor_context()
            self.statusBar().showMessage(f"{section}-{name}: 同步电压/电流积分窗不可用")
            return

        restored = (
            self._manual_intervals.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is None:
            start_us = float(default_context.t_start_s * 1e6)
            end_us = float(default_context.t_end_s * 1e6)
            self._focus_switching_local_view(
                section, start_us, end_us, name=name
            )
        else:
            start_us, end_us = map(float, restored)

        def _apply_interval(
            a_us: float,
            b_us: float,
            *,
            remember: bool,
        ) -> CommutationInductanceContext | None:
            context = self._commutation_inductance_context(
                section,
                float(a_us) * 1e-6,
                float(b_us) * 1e-6,
                exact_off_interval=section == "关断过程",
            )
            if self.result is None:
                return None
            unavailable = context is None
            if unavailable:
                self.result.unavailable_metrics.add(key)
                self.result_table.set_metric_unavailable(*key, True)
                self.result_table.set_metric_value(*key, None)
                self.statusBar().showMessage(
                    f"{section}-{name}: 当前 A/B 内没有有效的同步电压面积或 ΔIc"
                )
                return None
            assert context is not None
            if section == "开通":
                self.result.turn_on.ls_on = float(context.value_nh)
            else:
                self.result.turn_off.ls_off = float(context.value_nh)
            self.result.unavailable_metrics.discard(key)
            self.result_table.set_metric_unavailable(*key, False)
            self.result_table.set_metric_value(*key, context.value_nh)
            if remember:
                self._touch_manual_waveform_source()
                self._manual_intervals[key] = (
                    float(context.t_start_s * 1e6),
                    float(context.t_end_s * 1e6),
                )
            area_v_ns = context.voltage_area_vs * 1e9
            self.statusBar().showMessage(
                f"{section}-{name}: ∫uLdt={area_v_ns:.3f} V·ns, "
                f"ΔIc={context.delta_current_a:.3f} A, "
                f"{name}={context.value_nh:.3f} nH"
            )
            return context

        self.wave_plot.enable_interval_interaction(
            start_t_us=start_us,
            end_t_us=end_us,
            on_change=lambda ta, tb: _apply_interval(ta, tb, remember=True),
            mode="interval",
            channel="ic",
            a_channel="ic",
            b_channel="ic",
        )
        if restored is not None:
            _apply_interval(start_us, end_us, remember=False)
        else:
            area_v_ns = default_context.voltage_area_vs * 1e9
            self.statusBar().showMessage(
                f"{section}-{name}: A/B 为同步积分窗；"
                f"∫uLdt={area_v_ns:.3f} V·ns, "
                f"ΔIc={default_context.delta_current_a:.3f} A, "
                f"{name}={default_context.value_nh:.3f} nH"
            )

    def _enable_turn_on_delta_vce_interaction(self, *, focus_name: str = "ΔVce") -> None:
        self._active_slope_param = None
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        t = self.bundle.t
        dt = self.bundle.dt
        segs = self.result.segments
        i0, i1 = segs.turn_on
        i0 = max(0, min(i0, len(t) - 2))
        i1 = max(i0 + 2, min(i1, len(t) - 1))

        from dpt_extractor.models.waveform import bundle_total_current

        ic = bundle_total_current(self.bundle, self.profile)
        vce = self.bundle.get(self.profile.vce)
        abs_ic = np.abs(ic)

        # 与 Top 口径一致：以“电流近零开始抬升”时刻左侧 200ns 定义 Vce Top
        pre0 = max(0, i0 - int(300e-9 / dt))
        pre1 = max(pre0 + 5, i0)
        ic_base = float(np.percentile(abs_ic[pre0:pre1], 50)) if pre1 > pre0 else 0.0
        look1 = min(len(ic) - 1, i0 + int(600e-9 / dt))
        ic_ref = float(np.percentile(abs_ic[i0:look1], 95)) if look1 > i0 + 5 else float(np.max(abs_ic))
        rise_th = ic_base + max(0.02 * max(ic_ref, 1.0), 3.0)
        rise_idx = i0
        for k in range(i0, i1):
            if abs_ic[k] >= rise_th:
                rise_idx = k
                break
        w1 = max(1, rise_idx)
        w0 = max(0, w1 - int(200e-9 / dt))
        if w1 <= w0 + 5:
            w0 = max(0, i0 - int(200e-9 / dt))
            w1 = max(w0 + 6, i0)
        # Reuse the extraction-layer Top definition so the default Ha/Hb
        # difference is exactly the ΔVce value shown on the parameter card.
        # The local window above is retained only to place A on the nearest
        # raw Vce sample; it must not independently redefine the level.
        v_top = turn_on_vce_top_from_ic_rise(
            ic,
            vce,
            segs.pulse2_on,
            segs.pulse2_off,
            dt,
        )
        top_seg = vce[w0:w1] if w1 > w0 else vce[i0:i1]
        if len(top_seg) == 0:
            return
        top_local = int(np.argmin(np.abs(top_seg - v_top)))
        top_idx = (w0 + top_local) if w1 > w0 else (i0 + top_local)
        top_t_us = _nearest_raw_level_crossing_time_us(
            t, vce, v_top, top_idx, w0, max(w0 + 1, w1 - 1)
        )
        if top_t_us is None:
            top_t_us = _nearest_raw_level_crossing_time_us(
                t, vce, v_top, top_idx, pre0, i1
            )
        if top_t_us is None:
            top_t_us = float(t[top_idx] * 1e6)
        # The authoritative Top point is intentionally sampled from the
        # pre-rise plateau and can precede the compact turn_on segment by a
        # few samples.  The interaction search range must contain its own
        # default A cursor; otherwise entering the card is valid but the first
        # horizontal drag immediately clips A to a different crossing.
        delta_search_i0 = max(0, min(i0, w0, top_idx))
        delta_search_t0_us = float(t[delta_search_i0] * 1e6)
        delta_search_t1_us = float(t[i1] * 1e6)

        # Hb 初始位置：与提取层一致；三斜率取中间段中点，两斜率取主下降起点拐点。
        knee = _turn_on_delta_vce_knee_point(vce, i0, i1, dt, v_top)
        if knee is not None:
            move_idx, move_v = knee
        else:
            target_v = float(max(0.0, v_top - self.result.turn_on.delta_vce))
            cand = np.arange(i0, i1 + 1)
            if len(cand) == 0:
                return
            cand_right = cand[cand >= top_idx]
            if len(cand_right) == 0:
                cand_right = cand
            move_idx = int(cand_right[np.argmin(np.abs(vce[cand_right] - target_v))])
            move_v = float(vce[move_idx])
        move_t_us = _nearest_raw_level_crossing_time_us(
            t, vce, move_v, move_idx, i0, i1
        )
        if move_t_us is None:
            move_t_us = float(t[move_idx] * 1e6)

        # A/B describe the full physical Vce fall, independent from the
        # unchanged Top-to-knee Ha/Hb amplitude used by Delta Vce.
        stable_context = self._turn_on_vce_stable_cursor_context()
        if stable_context is None:
            range_a_t_us, range_b_t_us = top_t_us, move_t_us
        else:
            range_a_t_us = float(t[stable_context[0]] * 1e6)
            range_b_t_us = float(t[stable_context[1]] * 1e6)
            delta_search_t0_us = min(delta_search_t0_us, range_a_t_us)
            delta_search_t1_us = max(delta_search_t1_us, range_b_t_us)

        key = ("开通", "ΔVce")
        restored = (
            self._manual_delta_vce.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is None:
            self._focus_switching_local_view(
                "开通", range_a_t_us, range_b_t_us, name=focus_name
            )

        def _on_cursor_change(_fx_t: float, _fx_v: float, _mv_t: float, _mv_v: float, delta: float) -> None:
            # delta 已是两光标电压差绝对值（A、B 对称）
            self._save_manual_delta_vce("开通", _fx_t, _mv_t, _fx_v, _mv_v)
            if self.result is not None:
                self.result.turn_on.delta_vce = float(delta)
            self.result_table.set_metric_value("开通", "ΔVce", delta)
            self._sync_ls_on()
            ls_on = self.result.turn_on.ls_on if self.result is not None else 0.0
            self.statusBar().showMessage(
                f"开通ΔVce交互: A={_fx_v:.2f} V, B={_mv_v:.2f} V, "
                f"ΔVce={delta:.3f} V, Ls_on={ls_on:.3f} nH"
            )

        if restored is not None:
            a_t, b_t, ha_v, hb_v = restored
            self.wave_plot.enable_delta_vce_interaction(
                fixed_t_us=a_t,
                fixed_v=ha_v,
                move_t_us=b_t,
                move_v=hb_v,
                on_change=_on_cursor_change,
                search_t0_us=delta_search_t0_us,
                search_t1_us=delta_search_t1_us,
            )
            return

        self.wave_plot.enable_delta_vce_interaction(
            fixed_t_us=range_a_t_us,
            fixed_v=v_top,
            move_t_us=range_b_t_us,
            move_v=move_v,
            on_change=_on_cursor_change,
            search_t0_us=delta_search_t0_us,
            search_t1_us=delta_search_t1_us,
        )
        self._show_stored_metric_status("开通", "ΔVce")

    def _enable_turn_off_delta_vce_interaction(self, *, focus_name: str = "ΔVce") -> None:
        self._active_slope_param = None
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        t = self.bundle.t
        dt = self.bundle.dt
        vce = self.bundle.get(self.profile.vce)
        segs = self.result.segments
        off0, off1 = segs.turn_off
        off0 = max(0, min(off0, len(t) - 2))
        off1 = max(off0 + 2, min(off1, len(t) - 1))

        # Hb(Top)=母线电压（关断后阻断平台），与管线 ΔVce 参考一致（vce_off_max - ΔVce = Vdc）。
        # 不再用 rise_us±窗的 (max+min)/2：rise_us 偶发偏早会令窗横跨抬升沿而取到半幅值。
        v_top = float(max(0.0, self.result.turn_off.vce_off_max - self.result.turn_off.delta_vce))
        search = np.arange(off0, off1 + 1)
        if len(search) == 0:
            return

        peak_idx = int(search[np.argmax(vce[search])])
        peak_v = float(vce[peak_idx])

        # B 卡在尖峰之后的稳定阻断平台时间段，Hb 独立表示该平台电平；
        # 两者不再用同一个“上升沿同电平交点”冒充时间范围与电压参考。
        # Segmenter 的 off1 只是有限 post-off 窗；双脉冲的 canonical Vdc
        # 却来自第一、第二脉冲之间的阻断平台。把真实交点搜索有限延伸到
        # pulse2_on 前 200 ns，和平台取值上下文保持一致，不向后追逐第二脉冲。
        blocking_end = off1
        if (
            not self.result.single_pulse_mode
            and segs.pulse2_on > peak_idx
        ):
            blocking_end = max(
                off1,
                min(
                    len(t) - 1,
                    int(segs.pulse2_on) - max(1, int(200e-9 / dt)),
                ),
            )
        base_cursor_idx, top_cursor_idx = turn_off_delta_vce_cursor_range_indices(
            t,
            vce,
            off0,
            off1,
            dt,
            v_top,
            search_end=blocking_end,
        )
        base_cursor_t_us = float(t[base_cursor_idx] * 1e6)
        top_cursor_t_us = float(t[top_cursor_idx] * 1e6)
        key = ("关断过程", "ΔVce")
        restored = (
            self._manual_delta_vce.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is None:
            self._focus_switching_local_view(
                "关断过程", base_cursor_t_us, top_cursor_t_us, name=focus_name
            )

        # Ls_off 的电压面积只随手调 DeltaVce 幅值线性缩放；时间窗、电流变化量和
        # 自动参考幅值在本次交互期间都不会改变。保留进入交互时的等价比例，避免
        # 每个鼠标移动事件都重新扫描整段波形、重算关断 di/dt 稳态平台。
        ls_key = ("关断过程", "Ls_off")
        ls_reference_delta = float(self.result.turn_off.delta_vce)
        ls_reference_value = float(self.result.turn_off.ls_off)
        ls_off_per_volt = (
            ls_reference_value / ls_reference_delta
            if (
                ls_key not in self.result.unavailable_metrics
                and np.isfinite(ls_reference_delta)
                and ls_reference_delta > 1e-9
                and np.isfinite(ls_reference_value)
            )
            else None
        )

        def _on_cursor_change(
            _a_t: float,
            _ha_v: float,
            _b_t: float,
            _hb_v: float,
            delta: float,
        ) -> None:
            # delta 已是两光标电压差绝对值（A、B 对称）
            self._save_manual_delta_vce("关断过程", _a_t, _b_t, _ha_v, _hb_v)
            if self.result is not None:
                self.result.turn_off.delta_vce = float(delta)
            self.result_table.set_metric_value("关断过程", "ΔVce", delta)
            ls_unavailable = (
                self.result is None
                or ls_off_per_volt is None
                or not np.isfinite(delta)
                or delta <= 0.0
            )
            if self.result is not None:
                self.result.turn_off.ls_off = (
                    0.0 if ls_unavailable else float(ls_off_per_volt * delta)
                )
                if ls_unavailable:
                    self.result.unavailable_metrics.add(ls_key)
                else:
                    self.result.unavailable_metrics.discard(ls_key)
            self.result_table.set_metric_unavailable(*ls_key, ls_unavailable)
            self.result_table.set_metric_value(
                *ls_key,
                None if ls_unavailable or self.result is None else self.result.turn_off.ls_off,
            )
            ls_off = self.result.turn_off.ls_off if self.result is not None else 0.0
            self.statusBar().showMessage(
                f"关断ΔVce交互: A(Base稳定段)={_a_t:.3f} µs, "
                f"B(Top稳定段)={_b_t:.3f} µs, "
                f"Ha(尖峰)={_ha_v:.2f} V, Hb(Top)={_hb_v:.2f} V, "
                f"ΔVce={delta:.3f} V, Ls_off={ls_off:.3f} nH"
            )

        if restored is not None:
            a_t, b_t, ha_v, hb_v = restored
            self.wave_plot.enable_delta_vce_interaction(
                fixed_t_us=a_t,
                fixed_v=ha_v,
                move_t_us=b_t,
                move_v=hb_v,
                on_change=_on_cursor_change,
                search_t0_us=float(t[off0] * 1e6),
                search_t1_us=float(t[blocking_end] * 1e6),
            )
            return

        # A/B 展示 DeltaVce 的完整取值阶段：抬升前 Base 稳定段到尖峰后的
        # Top 稳定段。Ha/Hb 独立展示尖峰最大值和阻断 Top，保持既有数值口径。
        self.wave_plot.enable_delta_vce_interaction(
            fixed_t_us=base_cursor_t_us,
            fixed_v=peak_v,
            move_t_us=top_cursor_t_us,
            move_v=v_top,
            on_change=_on_cursor_change,
            search_t0_us=float(t[off0] * 1e6),
            search_t1_us=float(t[blocking_end] * 1e6),
        )
        self._show_stored_metric_status("关断过程", "ΔVce")

    def _enable_energy_interaction(self, section: str, name: str) -> None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        if name == "Err":
            self._enable_err_energy_interaction()
            return
        if name not in {"Eoff", "Eon"}:
            return
        self._enable_eoff_eon_energy_interaction(section, name)

    def _enable_power_interaction(self, section: str) -> None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        metric_name = power_metric_name(section)
        if {
            "关断过程": "Eoff",
            "开通": "Eon",
            "反向恢复": "Err",
        }.get(section) is None:
            self._enable_generic_parameter_interaction(section, metric_name)
            return
        restored = self._manual_intervals.get((section, metric_name))
        interval = restored or self._parameter_interval_us(section, metric_name)
        if interval is None:
            return
        t0_us, t1_us = restored if restored is not None else interval
        t0_us, t1_us = min(t0_us, t1_us), max(t0_us, t1_us)

        def _manual_power_extreme() -> tuple[float, float] | None:
            if not self._manual_cursors_apply_to_current_waveform():
                return None
            return self._manual_extreme_values.get((section, metric_name))

        def _boundary_channels() -> tuple[str, str]:
            # Without a visible W/kW trace, retain the physical/logical waves
            # that define this card's interval (Pdmax is independent of Err).
            return {
                "关断过程": ("vce", "ic"),
                "开通": ("ic", "vce"),
                # Pdmax brackets the Irr platforms, independently of Err.
                "反向恢复": ("irr", "irr"),
            }[section]

        if section in {"关断过程", "开通"}:
            from dpt_extractor.models.waveform import bundle_total_current

            raw_voltage = np.asarray(
                self.bundle.get(self.profile.vce), dtype=np.float64
            )
            raw_current = np.asarray(
                bundle_total_current(self.bundle, self.profile), dtype=np.float64
            )
            raw_power_w = raw_voltage * raw_current
            required_power_roles = ("vce", "ic")
            raw_power_absolute = False
        else:
            from dpt_extractor.models.waveform import (
                bundle_reverse_recovery_current,
            )

            raw_voltage = np.asarray(
                self.bundle.get(self.profile.v_diode), dtype=np.float64
            )
            raw_current = np.asarray(
                bundle_reverse_recovery_current(self.bundle, self.profile),
                dtype=np.float64,
            )
            raw_power_w = np.abs(raw_voltage) * np.abs(raw_current)
            required_power_roles = ("v_diode", "irr")
            raw_power_absolute = True

        def _raw_power_peak_kw(t0: float, t1: float) -> float | None:
            t = self.bundle.t
            lo_s, hi_s = sorted((float(t0) * 1e-6, float(t1) * 1e-6))
            i0 = int(np.searchsorted(t, lo_s, side="left"))
            i1 = int(np.searchsorted(t, hi_s, side="left"))
            i0 = max(0, min(i0, len(t) - 2))
            i1 = max(i0 + 1, min(i1, len(t) - 1))
            win = IntegrationWindow(i0, i1, float(t[i0]), float(t[i1]))
            return float(
                peak_power_kw(
                    raw_voltage,
                    raw_current,
                    win,
                    absolute=raw_power_absolute,
                )
            )

        def _raw_power_peak_point(
            t0: float,
            t1: float,
        ) -> tuple[float, float] | None:
            """Return the raw V*I peak in watts and its time for Ha display."""

            t = self.bundle.t
            lo_s, hi_s = sorted((float(t0) * 1e-6, float(t1) * 1e-6))
            i0 = int(np.searchsorted(t, lo_s, side="left"))
            i1 = int(np.searchsorted(t, hi_s, side="left"))
            i0 = max(0, min(i0, len(t) - 2))
            i1 = max(i0 + 1, min(i1, len(t) - 1))
            block = np.asarray(raw_power_w[i0:i1], dtype=np.float64)
            finite_indices = np.flatnonzero(np.isfinite(block))
            if len(finite_indices) == 0:
                return None
            local_idx = int(
                finite_indices[int(np.argmax(block[finite_indices]))]
            )
            peak_idx = i0 + local_idx
            return float(raw_power_w[peak_idx]), float(t[peak_idx] * 1e6)

        def _power_peak(t0: float, t1: float):
            raw_peak_kw = _raw_power_peak_kw(t0, t1)
            return self.wave_plot.power_peak_in_window(
                min(t0, t1),
                max(t0, t1),
                target_w=(
                    float(raw_peak_kw) * 1000.0
                    if raw_peak_kw is not None
                    else None
                ),
                prefer_abs=raw_power_absolute,
                required_roles=required_power_roles,
                expected_power_w=raw_power_w,
            )

        def _power_peak_binding(
            t0: float,
            t1: float,
        ) -> tuple[tuple[str, float, float, float] | None, bool]:
            """Return (display peak, whether it also owns A/B)."""

            matched_trace = _power_peak(t0, t1)
            if matched_trace is not None:
                return matched_trace, True
            # Pmax still needs an honest maximum reference even when this TSS
            # only carries a different power Math (for example RR CH3*CH5).
            # Use an internal W coordinate for Ha; keep A/B on the unchanged
            # Vce/Ic loss boundaries.  Pdmax keeps its established behavior.
            if section not in {"关断过程", "开通"}:
                return None, False
            point = _raw_power_peak_point(t0, t1)
            if point is None:
                return None, False
            peak_w, peak_t_us = point
            reference_channel = self.wave_plot.parameter_power_reference_channel(
                raw_power_w,
                legend="Pmax",
            )
            return (
                reference_channel,
                float(peak_w),
                float(peak_w),
                float(peak_t_us),
            ), False

        def _store_power_peak(value_kw: float) -> None:
            if section == "关断过程":
                self.result.turn_off.pmax = value_kw
            elif section == "开通":
                self.result.turn_on.pmax = value_kw
            elif section == "反向恢复":
                self.result.reverse_recovery.pdmax = value_kw
            self.result_table.set_metric_value(section, metric_name, value_kw)

        def _on_horizontal_power_change(
            which: str,
            t0: float,
            t1: float,
            ha_value: float,
            _hb_value: float,
        ) -> None:
            if which != "ha":
                return
            channel, valid = self.wave_plot._horizontal_cursor_binding("ha")
            if not valid:
                return
            metric_kw = (
                self.wave_plot.power_value_w_for_channel(channel, ha_value)
                / 1000.0
            )
            lo, hi = min(float(t0), float(t1)), max(float(t0), float(t1))
            self._touch_manual_waveform_source()
            self._manual_intervals[(section, metric_name)] = (lo, hi)
            self._manual_extreme_values[(section, metric_name)] = (
                float(ha_value),
                float(metric_kw),
            )
            _store_power_peak(float(metric_kw))
            self.statusBar().showMessage(
                f"{section}-{metric_name}: 手动 Ha={metric_kw:.3f} kW；"
                + ("A/B 保持电流稳定平台区间" if section == "反向恢复" else "A/B 保持损耗边界")
                + "，已保存到报告参数"
            )

        def _with_manual_power_peak(
            matched_peak: tuple[str, float, float, float] | None,
        ) -> tuple[str, float, float, float] | None:
            manual = _manual_power_extreme()
            if matched_peak is None or manual is None:
                return matched_peak
            channel, _peak_w, _peak_value, peak_t_us = matched_peak
            _manual_line_value, manual_metric_kw = manual
            unit_w = self.wave_plot.power_value_w_for_channel(channel, 1.0)
            display_value = (
                float(manual_metric_kw) * 1000.0 / unit_w
                if abs(unit_w) > 1e-15
                else float(_manual_line_value)
            )
            return (
                channel,
                float(manual_metric_kw) * 1000.0,
                float(display_value),
                float(peak_t_us),
            )

        def _apply_power_peak(t0: float, t1: float, *, remember: bool) -> bool:
            lo, hi = min(t0, t1), max(t0, t1)
            peak_kw = _raw_power_peak_kw(lo, hi)
            if peak_kw is None:
                return False
            manual = _manual_power_extreme()
            stored_kw = float(manual[1]) if manual is not None else float(peak_kw)
            _store_power_peak(stored_kw)
            if remember:
                self._touch_manual_waveform_source()
                self._manual_intervals[(section, metric_name)] = (lo, hi)
            matched, peak_owns_vertical = _power_peak_binding(lo, hi)
            matched = _with_manual_power_peak(matched)
            if matched is None:
                self.wave_plot.apply_power_peak_binding(
                    boundary_a_channel=boundary_a,
                    boundary_b_channel=boundary_b,
                )
                self.statusBar().showMessage(
                    f"{section}-{metric_name}: 未显示功率波形，"
                    f"按原始 V×I 重算 {float(peak_kw):.3f} kW，"
                    f"A/B={lo:.3f}~{hi:.3f}µs"
                )
                return True
            channel, _trace_peak_w, peak_value, peak_t_us = matched
            self.wave_plot.apply_power_peak_binding(
                boundary_a_channel=boundary_a,
                boundary_b_channel=boundary_b,
                peak_channel=channel,
                peak_value=float(peak_value),
                peak_t_us=float(peak_t_us),
                peak_owns_vertical=peak_owns_vertical,
            )
            if peak_owns_vertical:
                self.statusBar().showMessage(
                    f"{section}-{metric_name}: 原始 V×I={peak_kw:.3f} kW "
                    f"({channel} 用于 A/B/Ha 显示；卡值按原始 V×I，"
                    f"{lo:.3f}~{hi:.3f}µs)"
                )
            else:
                self.statusBar().showMessage(
                    f"{section}-{metric_name}: Ha=原始 Vce×Ic 峰值 "
                    f"{peak_kw:.3f} kW；A/B 保持损耗边界 "
                    f"{lo:.3f}~{hi:.3f}µs"
                )
            return True

        matched, peak_owns_vertical = _power_peak_binding(t0_us, t1_us)
        matched = _with_manual_power_peak(matched)
        boundary_a, boundary_b = _boundary_channels()
        interval_channel = (
            matched[0]
            if matched is not None and peak_owns_vertical
            else boundary_a
        )
        endpoint_a = interval_channel
        endpoint_b = (
            interval_channel
            if matched is not None and peak_owns_vertical
            else boundary_b
        )
        if restored is None or not self.wave_plot.current_local_x_window_contains_us(
            t0_us,
            t1_us,
        ):
            self._focus_switching_local_view(
                section, t0_us, t1_us, name=metric_name
            )
        self.wave_plot.enable_interval_interaction(
            start_t_us=t0_us,
            end_t_us=t1_us,
            on_change=lambda ta, tb: _apply_power_peak(ta, tb, remember=True),
            show_horizontal_peak=matched is not None,
            mode="power_peak",
            channel=interval_channel,
            a_channel=endpoint_a,
            b_channel=endpoint_b,
            on_horizontal_change=_on_horizontal_power_change,
        )
        if matched is None:
            self.wave_plot.apply_power_peak_binding(
                boundary_a_channel=boundary_a,
                boundary_b_channel=boundary_b,
            )
            if restored is not None:
                _apply_power_peak(t0_us, t1_us, remember=False)
                return
            self.statusBar().showMessage(
                f"{section}-{metric_name}: 未显示功率波形，A/B 使用"
                f"{boundary_a}/{boundary_b} "
                + ("电流稳定平台边界" if section == "反向恢复" else "损耗边界")
                + "，拖动后按原始 V×I 重算"
            )
            return
        channel, peak_w, peak_value, peak_t_us = matched
        self.wave_plot.apply_power_peak_binding(
            boundary_a_channel=boundary_a,
            boundary_b_channel=boundary_b,
            peak_channel=channel,
            peak_value=float(peak_value),
            peak_t_us=float(peak_t_us),
            peak_owns_vertical=peak_owns_vertical,
        )
        manual = _manual_power_extreme()
        if manual is not None:
            _store_power_peak(float(manual[1]))
        if restored is not None:
            # The Math trace is only the display source for A/B/Ha.  A saved
            # interval must restore the same authoritative raw V×I card value
            # used while dragging; otherwise a scaled-but-shape-compatible
            # Math expression (for example 0.8*Vce*Ic) silently rewrites the
            # report value every time the user re-enters Pmax/Pdmax.
            _apply_power_peak(t0_us, t1_us, remember=False)
            return
        if peak_owns_vertical:
            self.statusBar().showMessage(
                f"{section}-{metric_name}: {float(peak_w) / 1000.0:.3f} kW "
                f"({channel} 用于 A/B/Ha 显示；卡值按原始 V×I，"
                f"{t0_us:.3f}~{t1_us:.3f}µs，拖动 A/B 后重算)"
            )
        else:
            self.statusBar().showMessage(
                f"{section}-{metric_name}: Ha=原始 Vce×Ic 峰值 "
                f"{float(peak_w) / 1000.0:.3f} kW；A/B 保持损耗边界，"
                "拖动 A/B 后按原始 V×I 重算"
            )

    def _enable_err_energy_interaction(self) -> None:
        """Err：Ha=Irr 平台、Hb=V_二极管 基线，A/B 交点 + 四光标围成积分区（同 Eon）。"""
        self._active_slope_param = None
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        t = self.bundle.t
        dt = self.bundle.dt
        segs = self.result.segments
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        v_diode = self.bundle.get(self.profile.v_diode)
        rr0, rr1 = segs.reverse_recovery
        on1 = segs.turn_on[1]
        from dpt_extractor.metrics.iec_windows import err_recovery_peak_index

        completed = self._rr_measurement_window_indices()
        rr_context_i1 = completed[2] if completed is not None else rr1
        ipk = err_recovery_peak_index(irr[rr0 : rr_context_i1 + 1], dt)
        ipk_global = rr0 + ipk
        markers = self._extracted_energy_context("反向恢复")
        if markers is None:
            markers = err_energy_markers(
                t,
                irr,
                v_diode,
                rr0,
                rr_context_i1,
                dt,
                i_search_end=on1,
                vge=self.bundle.get(self.profile.vge),
                pulse1_off=segs.pulse1_off,
                pulse2_on=segs.pulse2_on,
                pulse2_off=segs.pulse2_off,
                dc_current=self.result.idc,
                lower_bridge_irr_from_ic_minus_il=self.profile.irr_from_ic_minus_il,
            )
        search_t0 = float(t[rr0] * 1e6)
        search_t1 = float(t[on1] * 1e6)
        edge_a, edge_b = "falling", "rising"
        ha_channel, hb_channel, a_channel, b_channel = "irr", "v_diode", "irr", "v_diode"
        a_anchor_us = float(t[ipk_global] * 1e6)

        def _idx_from_t_us(t_us: float) -> int:
            ts = t_us * 1e-6
            idx = int(np.searchsorted(t, ts, side="left"))
            return max(0, min(idx, len(t) - 1))

        def _on_energy_change(
            ta_us: float, tb_us: float, ha_a: float, hb_v: float
        ) -> None:
            i0w = _idx_from_t_us(min(ta_us, tb_us))
            i1w = _idx_from_t_us(max(ta_us, tb_us))
            if i1w <= i0w + 1:
                return
            self._touch_manual_waveform_source()
            self._manual_energy[("反向恢复", "Err")] = (
                float(ta_us),
                float(tb_us),
                float(ha_a),
                float(hb_v),
            )
            lo, hi = min(float(ta_us), float(tb_us)), max(float(ta_us), float(tb_us))
            self._manual_intervals[("反向恢复", "Err")] = (lo, hi)
            win = IntegrationWindow(i0w, i1w, float(t[i0w]), float(t[i1w]))
            val = float(integrate_err_recovery(t, v_diode, irr, win))
            self.result.reverse_recovery.err = val
            self.result_table.set_metric_value("反向恢复", "Err", val)
            self.statusBar().showMessage(
                f"反向恢复-Err: Ha(Irr)={ha_a:.2f}A Hb(Vd)={hb_v:.2f}V "
                f"A={ta_us:.3f}µs B={tb_us:.3f}µs, Err={val:.3f} mJ"
            )

        legacy = self._manual_intervals.get(("反向恢复", "Err"))
        restored = (
            self._manual_energy.get(("反向恢复", "Err"))
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is not None:
            ta_us, tb_us, ha_a, hb_v = restored
        elif legacy is not None:
            ta_us, tb_us = legacy
            ha_a, hb_v = markers.ha_v, markers.hb_a
        else:
            ta_us = markers.t_start * 1e6
            tb_us = markers.t_end * 1e6
            ha_a, hb_v = markers.ha_v, markers.hb_a
        search_t0 = min(search_t0, float(ta_us), float(tb_us))
        search_t1 = max(search_t1, float(ta_us), float(tb_us))

        # 首次进入 Err 时将恢复区放到推荐位置；已经存在手动 energy
        # 光标时，用户可能刚刚平移/缩放到要复核的局部区域。二次点击只恢复
        # 光标和交互状态，不应覆盖当前 X 轴视图。
        if (
            (restored is None and legacy is None)
            or not self.wave_plot.current_local_x_window_contains_us(
                ta_us,
                tb_us,
            )
        ):
            self._focus_switching_local_view(
                "反向恢复",
                min(ta_us, tb_us),
                max(ta_us, tb_us),
                name="Err",
            )
        self.wave_plot.enable_energy_loss_interaction(
            search_t0,
            search_t1,
            ta_us,
            tb_us,
            ha_a,
            hb_v,
            _on_energy_change,
            edge_a=edge_a,
            edge_b=edge_b,
            b_channel=b_channel,
            ha_channel=ha_channel,
            hb_channel=hb_channel,
            a_channel=a_channel,
            a_anchor_us=a_anchor_us,
            rise_a_mode=None,
            fall_a_mode="err_irr",
            rise_b_mode="err_vd",
            peak_channels=("irr", "v_diode"),
            sync_cursors_from_levels=False,
            lower_bridge_irr_from_ic_minus_il=self.profile.irr_from_ic_minus_il,
        )
        if restored is None and legacy is None:
            self._show_stored_metric_status("反向恢复", "Err")

    def _enable_eoff_eon_energy_interaction(self, section: str, name: str) -> None:
        """启用损耗卡尺；Eoff 可用稳定平台端点，Eon 保持电平交点。

        Ha/Hb 始终是提取层的平台值；A/B 直接拥有积分窗口。拖动期间只更新
        轻量显示，松开后才重算并保存手动 Eoff/Eon 与 Pmax。
        """
        self._active_slope_param = None
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        power_name = power_metric_name(section)
        t = self.bundle.t
        dt = self.bundle.dt
        segs = self.result.segments
        from dpt_extractor.models.waveform import bundle_total_current

        ic = bundle_total_current(self.bundle, self.profile)
        vce = self.bundle.get(self.profile.vce)

        if section == "关断过程" and name in {"Eoff", power_name, "Pdmax"}:
            markers = self._extracted_energy_context("关断过程")
            if markers is None:
                markers = eoff_energy_markers(
                    t,
                    ic,
                    vce,
                    segs.turn_off[0],
                    segs.turn_off[1],
                    segs.pulse1_off,
                    dt,
                    pre_ns=self.cfg.energy.eoff_pre_ns,
                    pulse1_on=segs.pulse1_on,
                )
            edge_a, edge_b = "rising", "falling"
            b_channel, b_level_vce = "ic", None
            ha_channel, hb_channel, a_channel = "vce", "ic", "vce"
            search_t0 = float(t[segs.turn_off[0]] * 1e6)
            search_t1 = float(t[segs.turn_off[1]] * 1e6)
            # 须在主 Vce 抬升前搜索；勿用 pulse1_off 作 anchor（会在关断沿之后误找）
            a_anchor_us = max(
                search_t0,
                float(markers.t_start * 1e6) - 0.15,
            )
            rise_a_mode = "eoff_vce"
            fall_b_mode = "eoff_ic_fall"
        else:
            markers = self._extracted_energy_context("开通")
            if markers is None:
                markers = eon_energy_markers(
                    t,
                    ic,
                    vce,
                    segs.turn_on[0],
                    segs.turn_on[1],
                    segs.pulse2_on,
                    dt,
                    pulse1_off=segs.pulse1_off,
                )
            edge_a, edge_b = "rising", "falling"
            ha_channel, a_channel, hb_channel = "ic", "ic", "vce"
            b_channel = "vce"
            b_level_vce = None
            on_ref = (
                segs.pulse2_on
                if segs.turn_on[0] <= segs.pulse2_on <= segs.turn_on[1]
                else segs.turn_on[0]
            )
            a_anchor_us = float(t[on_ref] * 1e6) - 50.0
            rise_a_mode = "eon_ic"
            fall_b_mode = "eon_vce_fall"
            search_t0 = float(t[segs.turn_on[0]] * 1e6)
            search_t1 = float(t[segs.turn_on[1]] * 1e6)

        def _idx_from_t_us(t_us: float) -> int:
            ts = t_us * 1e-6
            idx = int(np.searchsorted(t, ts, side="left"))
            return max(0, min(idx, len(t) - 1))

        def _on_energy_change(
            ta_us: float, tb_us: float, ha_v: float, hb_a: float
        ) -> None:
            i0 = _idx_from_t_us(min(ta_us, tb_us))
            i1 = _idx_from_t_us(max(ta_us, tb_us))
            if i1 <= i0 + 1:
                return
            self._touch_manual_waveform_source()
            self._manual_energy[(section, name)] = (
                float(ta_us),
                float(tb_us),
                float(ha_v),
                float(hb_a),
            )
            lo, hi = min(float(ta_us), float(tb_us)), max(float(ta_us), float(tb_us))
            self._manual_intervals[(section, name)] = (lo, hi)
            self._manual_intervals[(section, power_name)] = (lo, hi)
            win = IntegrationWindow(i0, i1, float(t[i0]), float(t[i1]))
            val = float(integrate_vi_window(t, vce, ic, win))
            pmax = float(peak_power_kw(vce, ic, win))
            if section == "关断过程":
                self.result.turn_off.eoff = val
                self.result.turn_off.pmax = pmax
                self.result_table.set_metric_value("关断过程", power_name, pmax)
                self.result_table.set_metric_value("关断过程", "Eoff", val)
            else:
                self.result.turn_on.eon = val
                self.result.turn_on.pmax = pmax
                self.result_table.set_metric_value("开通", power_name, pmax)
                self.result_table.set_metric_value("开通", "Eon", val)
            if section == "开通":
                ha_txt = f"Ha(Ic)={ha_v:.2f}A"
                hb_txt = f"Hb(Vce)={hb_a:.2f}V"
            else:
                ha_txt = f"Ha(Vce)={ha_v:.2f}V"
                hb_txt = f"Hb(Ic)={hb_a:.2f}A"
            self.statusBar().showMessage(
                f"{section}-{name}: {ha_txt} {hb_txt} "
                f"A={ta_us:.3f}µs B={tb_us:.3f}µs, {power_name}={pmax:.3f} kW, {name}={val:.3f} mJ"
            )

        key = (section, name)
        restored = (
            self._manual_energy.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is not None:
            ta_us, tb_us, ha_v, hb_v = restored
            search_t0 = min(search_t0, float(ta_us), float(tb_us))
            search_t1 = max(search_t1, float(ta_us), float(tb_us))
            if not self.wave_plot.current_local_x_window_contains_us(
                ta_us,
                tb_us,
            ):
                self._focus_switching_local_view(
                    section, ta_us, tb_us, name=name
                )
            self.wave_plot.enable_energy_loss_interaction(
                search_t0,
                search_t1,
                ta_us,
                tb_us,
                ha_v,
                hb_v,
                _on_energy_change,
                edge_a=edge_a,
                edge_b=edge_b,
                b_channel=b_channel,
                b_level_vce=b_level_vce,
                ha_channel=ha_channel,
                hb_channel=hb_channel,
                a_channel=a_channel,
                a_anchor_us=a_anchor_us,
                rise_a_mode=rise_a_mode,
                fall_b_mode=fall_b_mode,
                sync_cursors_from_levels=False,
            )
            return

        ta_us = markers.t_start * 1e6
        tb_us = markers.t_end * 1e6
        search_t0 = min(search_t0, float(ta_us), float(tb_us))
        search_t1 = max(search_t1, float(ta_us), float(tb_us))
        self._focus_switching_local_view(
            section, ta_us, tb_us, name=name
        )
        # 2026-11-25 用户拍板：Ha 横线一律使用提取层权威电平。stable_platforms
        # 模式下该电平已由提取层取成 A 所在 Base 稳定带的稳健值，因此横线必然
        # 穿过 A；2026-11-19「用户 #2 门控版」另取一套导通平台电平的做法已作废。
        display_ha_v = float(markers.ha_v)
        self.wave_plot.enable_energy_loss_interaction(
            search_t0,
            search_t1,
            ta_us,
            tb_us,
            display_ha_v,
            markers.hb_a,
            _on_energy_change,
            edge_a=edge_a,
            edge_b=edge_b,
            b_channel=b_channel,
            b_level_vce=b_level_vce,
            ha_channel=ha_channel,
            hb_channel=hb_channel,
            a_channel=a_channel,
            a_anchor_us=a_anchor_us,
            rise_a_mode=rise_a_mode,
            fall_b_mode=fall_b_mode,
            sync_cursors_from_levels=False,
        )
        self._show_stored_metric_status(section, name)

    def _auto_align_irr_channel_baseline(self, irr: np.ndarray, i0: int, i1: int) -> None:
        """整段 Irr 波形 (max+min)/2 对齐 0 格（与导入时示波器规则一致）。"""
        _ = irr, i0, i1
        self.wave_plot._auto_center_channel("irr")

    def _saved_trr_measure_state(
        self,
    ) -> tuple[float, float, float, float, int | None] | None:
        """再次点击 Trr 时恢复用户上次拖动的 Ha/A/B。"""
        if (
            not self._manual_cursors_apply_to_current_waveform()
            or self._manual_trr_measure is None
        ):
            return None
        live = self.wave_plot.read_trr_measure_state()
        if live is not None:
            return live
        return self._manual_trr_measure

    def _enable_irr_interaction(self) -> None:
        """Irr: stable forward-to-recovered range, Ha=Base, Hb=peak."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        t = self.bundle.t
        segs = self.result.segments
        rr0, rr1 = segs.reverse_recovery
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        default_context = self._rr_irr_cursor_context()

        interval = self._parameter_interval_us("反向恢复", "Irr")
        restored = self._manual_intervals.get(("反向恢复", "Irr"))
        restored_horizontal = (
            self._manual_extreme_references.get(("反向恢复", "Irr"))
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if restored is not None:
            t0_us, t1_us = restored
        elif interval is not None:
            t0_us, t1_us = interval
        else:
            t0_us = float(t[rr0] * 1e6)
            t1_us = float(t[rr1] * 1e6)

        if restored is None:
            self._auto_align_irr_channel_baseline(irr, rr0, rr1)

        def _apply_irr_interval(
            t0_us: float, t1_us: float, *, remember: bool
        ) -> None:
            i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
            i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
            i0 = max(0, min(i0, len(t) - 1))
            i1 = max(i0 + 1, min(i1, len(t) - 1))
            peak_idx = self._irr_peak_index_interactive(irr, i0, i1)
            signed_peak = (
                0.0
                if peak_idx is None
                else float(np.asarray(irr, dtype=np.float64)[peak_idx])
            )
            val = abs(float(signed_peak))
            if remember:
                self._touch_manual_waveform_source()
                self._manual_intervals[("反向恢复", "Irr")] = (
                    min(t0_us, t1_us),
                    max(t0_us, t1_us),
                )
            self.wave_plot.set_interval_peak_on_hb(
                signed_peak,
                channel="irr",
            )
            if restored_horizontal is not None:
                self.wave_plot.set_irr_base_on_ha(
                    float(restored_horizontal[0]),
                    channel="irr",
                )
            elif default_context is not None:
                self.wave_plot.set_irr_base_on_ha(
                    float(default_context[2]),
                    channel="irr",
                )
            if peak_idx is not None:
                self.wave_plot.set_cursor_auxiliary_point(
                    "irr",
                    float(t[peak_idx] * 1e6),
                    signed_peak,
                )
            if self.result is None:
                return
            self.result.reverse_recovery.irr = val
            self.result_table.set_metric_value("反向恢复", "Irr", val)
            self.statusBar().showMessage(
                f"反向恢复 Irr: {val:.3f}A（A/B=峰值左右各300ns的取值区间，"
                "Hb=反向恢复尖峰，Ha=恢复Base）  "
                f"[{min(t0_us, t1_us):.3f}~{max(t0_us, t1_us):.3f}µs]"
            )

        def _on_irr_interval(t0_us: float, t1_us: float) -> None:
            _apply_irr_interval(t0_us, t1_us, remember=True)

        if restored is None:
            self._focus_switching_local_view(
                "反向恢复", t0_us, t1_us, name="Irr"
            )
        self.wave_plot.enable_irr_peak_interaction(t0_us, t1_us, _on_irr_interval)
        _apply_irr_interval(t0_us, t1_us, remember=restored is not None)

    def _enable_trr_interaction(self) -> None:
        """Trr：Hb=I_RM 尖峰，Ha=峰后恢复稳定平台的可见中线。"""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return
        from dpt_extractor.metrics.irr_measure import (
            default_irr_trr_measure,
        )
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        t = self.bundle.t
        segs = self.result.segments
        i0, i1 = segs.reverse_recovery
        on0, on1 = segs.turn_on
        t0_us = float(t[i0] * 1e6)
        t1_us = float(t[i1] * 1e6)
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)

        saved = self._saved_trr_measure_state()
        if saved is None:
            self._auto_align_irr_channel_baseline(irr, i0, i1)
            m = default_irr_trr_measure(
                t,
                irr,
                i0,
                i1,
                segs.pulse2_on,
                on0,
                on1,
                pulse2_off=segs.pulse2_off,
            )
            if m is None:
                self.wave_plot.clear_parameter_cursor_context()
                self.statusBar().showMessage(
                    "反向恢复-Trr: 无法在逻辑 Irr 主瓣上取得完整稳定平台中线交点，光标不可用"
                )
                return
            ha_a, hb_a = m.ha, m.hb
            ta_us, tb_us = m.ta_s * 1e6, m.tb_s * 1e6
            peak_idx = m.peak_idx
            trr_init = m.trr_ns
        else:
            ha_a, hb_a, ta_us, tb_us, peak_idx = saved
            trr_init = abs(tb_us - ta_us) * 1e3
        pulse2_off_idx = max(0, min(int(segs.pulse2_off), len(t) - 1))
        if peak_idx is None or pulse2_off_idx <= int(peak_idx):
            self.wave_plot.clear_parameter_cursor_context()
            self.statusBar().showMessage(
                "反向恢复-Trr: 第二脉冲关断界早于恢复峰，光标不可用"
            )
            return
        fall_end_idx = reverse_recovery_tail_end_index(
            t,
            i1,
            on1,
            peak_idx=peak_idx,
            pulse2_off=segs.pulse2_off,
            dt=self.bundle.dt,
        )
        fall_end_idx = min(fall_end_idx, pulse2_off_idx - 1)
        t1_us = max(t1_us, float(t[fall_end_idx] * 1e6))

        def _on_trr_measure(
            ha: float,
            hb: float,
            ta_us: float,
            tb_us: float,
            trr_ns: float,
        ) -> None:
            if self.result is None:
                return
            pk = self.wave_plot._interactive_irr_peak_idx
            self._touch_manual_waveform_source()
            self._manual_trr_measure = (ha, hb, ta_us, tb_us, pk)
            self.result.reverse_recovery.trr = float(trr_ns)
            self.result_table.set_metric_value("反向恢复", "Trr", trr_ns)
            self.statusBar().showMessage(
                f"反向恢复 Trr={trr_ns:.3f}ns（手动卡尺；"
                f"A={ta_us:.3f}µs B={tb_us:.3f}µs，"
                f"Ha={ha:.2f}A，Hb={hb:.2f}A）"
            )

        if saved is None:
            self._focus_switching_local_view(
                "反向恢复",
                ta_us,
                max(tb_us, t1_us),
                name="Trr",
            )
        self.wave_plot.enable_trr_measure_interaction(
            t0_us,
            t1_us,
            ha_a,
            hb_a,
            ta_us,
            tb_us,
            _on_trr_measure,
            peak_idx=peak_idx,
            i_fall_end_idx=fall_end_idx,
        )
        if saved is not None:
            _on_trr_measure(ha_a, hb_a, ta_us, tb_us, trr_init)
        else:
            stable_a = m.stable_level
            stable_text = (
                f"，恢复平台={float(stable_a):.2f}A"
                if stable_a is not None
                else ""
            )
            self.statusBar().showMessage(
                f"反向恢复 Trr={trr_init:.3f}ns（Hb=I_RM尖峰 {hb_a:.2f}A，"
                f"Ha=恢复稳定平台中线 {ha_a:.2f}A{stable_text}；"
                f"A/B=Ha与主瓣上升/下降沿首交点）"
            )

    def _channel_for_param(self, section: str, name: str) -> str:
        """参数 → 波形通道（用于横向光标按该通道 V/div 换算定位）。"""
        if section == "短路过程":
            if name == "短路电流Imax":
                return "ic"
            if name in {"短路能量Esc_本管", "短路能量Esc_对管"}:
                return "ic"
            if name == "应力Vpeak_本管":
                return "vce"
            if name == "应力Vpeak_对管":
                return "v_diode"
            if name == "Desat动作时间":
                return self._short_circuit_desat_channel() or "ic"
            return "ic"
        if name in {"Ic_off_max", "Ic_on_max", "开通电流"}:
            return "ic"
        if name in {"Vce_off_max", "Vce_on_max", "ΔVce"}:
            return "vce"
        if name == "Irr":
            return "irr"
        if name == "Vrr":
            return "v_diode"
        if name == "串扰电压":
            return "vge_other"
        return "ic"

    def _cursor_endpoint_channels_for_param(
        self, section: str, name: str
    ) -> tuple[str | None, str | None]:
        """Semantic A/B waveform sources for mixed-boundary interval rows."""

        timing = {
            ("开通", "Ton"): ("vge", "ic"),
            ("开通", "Td_on"): ("vge", "ic"),
            ("开通", "Tr"): ("ic", "ic"),
            ("关断过程", "Toff"): ("vge", "ic"),
            ("关断过程", "Td_off"): ("vge", "ic"),
            ("关断过程", "Tf"): ("ic", "ic"),
        }
        bound = timing.get((section, name))
        if bound is not None:
            return bound
        extrema = {
            # Ic_off_max spans the physical turn-off stage: A is the Vce Base
            # band before its rise, B is the Ic Base band after its fall.
            ("关断过程", "Ic_off_max"): ("vce", "ic"),
            # Voltage maxima span their stable platform transition; Ha remains
            # the independent extraction-owned overshoot/maximum.
            ("关断过程", "Vce_off_max"): ("vce", "vce"),
            # Ic_on_max spans the Ic transition itself: Base before the rise
            # through the first stable Top band after the ringing settles.
            ("开通", "Ic_on_max"): ("ic", "ic"),
            ("开通", "Vce_on_max"): ("vce", "vce"),
            ("反向恢复", "Vrr"): ("v_diode", "v_diode"),
        }
        bound = extrema.get((section, name))
        if bound is not None:
            return bound
        if section == "短路过程" and name in {
            "应力Vpeak_本管",
            "应力Vpeak_对管",
        }:
            voltage_channel = (
                self.profile.v_diode
                if name == "应力Vpeak_对管"
                else self.profile.vce
            )
            context = self._short_circuit_vpeak_default_context(
                voltage_channel,
                gate_channel=self.profile.vge,
            )
            boundary_role = (
                context.boundary_source if context is not None else "vge"
            )
            return boundary_role, boundary_role
        if section == "短路过程" and name == "Desat动作时间":
            desat_channel = self._short_circuit_desat_channel()
            return "vge", desat_channel
        return None, None

    def _enable_turn_on_current_interaction(self) -> None:
        """开通电流：A↔Hb、B↔Ha，与 ΔVce 相同实时贴波形交点；数值=Ha(|Ic@B|)。"""
        self._active_slope_param = None
        if self.bundle is None or self.result is None:
            return
        interval = self._parameter_interval_us("开通", "开通电流")
        if interval is None:
            return
        t = self.bundle.t
        dt = self.bundle.dt
        t_search_lo, t_search_hi = min(interval), max(interval)
        restored = (
            self._manual_turn_on_current
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )

        def _idx_from_t_us(t_us: float) -> int:
            idx = int(np.searchsorted(t, t_us * 1e-6, side="left"))
            return max(0, min(idx, len(t) - 1))

        def _on_turn_on_current_change(
            t_a_us: float, t_b_us: float, hb: float, ha: float
        ) -> None:
            i_val = float(ha)
            self.result.turn_on.turn_on_current = i_val
            self.result_table.set_metric_value("开通", "开通电流", i_val)
            self._touch_manual_waveform_source()
            self._manual_turn_on_current = (
                float(t_a_us),
                float(t_b_us),
                float(hb),
                float(ha),
            )
            self.statusBar().showMessage(
                f"开通-开通电流: A={t_a_us:.3f}us Hb={hb:.2f}A | "
                f"B={t_b_us:.3f}us Ha={ha:.2f}A → 值={i_val:.2f}A"
            )

        i0 = _idx_from_t_us(t_search_lo)
        i1 = _idx_from_t_us(t_search_hi)
        from dpt_extractor.metrics.plateau_level import (
            turn_on_ic_b_cross_ha_us,
            turn_on_ic_link_default_times,
        )
        from dpt_extractor.models.waveform import bundle_total_current

        # 带符号：下桥导通前基线为负，光标须贴真实波形（上桥电流为正，等价不变）
        ic = bundle_total_current(self.bundle, self.profile)
        event_end_idx = self.result.segments.pulse2_off
        if restored is not None:
            t_a_us, t_b_us, hb0, ha0 = restored
        else:
            vge10_s: float | None = None
            try:
                timing = self._turn_on_timing_instants()
                vge10_s = timing.t_v10_s
            except Exception:
                vge10_s = None
            t_a_us, t_b_us, hb0, ha0 = turn_on_ic_link_default_times(
                t,
                ic,
                i0,
                i1,
                dt,
                event_end_idx=event_end_idx,
                vge10_s=vge10_s,
                detect_window_ns=self.cfg.smoothing.detect_window_ns,
            )
            if not all(
                np.isfinite(value) for value in (t_a_us, t_b_us, hb0, ha0)
            ) or not t_a_us < t_b_us:
                self.wave_plot.clear_parameter_cursor_context()
                self.statusBar().showMessage(
                    "开通-开通电流: 本次开通主沿与稳定平台没有真实交点，默认光标不可用"
                )
                return
            if self.result is not None:
                ha0 = float(self.result.turn_on.turn_on_current)
                # The card value is authoritative.  Recompute B against that
                # final displayed Ha so a future pipeline fallback cannot leave
                # the vertical cursor attached to an older platform level.
                t_b_us = turn_on_ic_b_cross_ha_us(
                    t,
                    ic,
                    i0,
                    i1,
                    ha0,
                    dt,
                    event_end_idx=event_end_idx,
                )

        if restored is None:
            self._focus_switching_local_view(
                "开通", t_a_us, t_b_us, name="开通电流"
            )
        self.wave_plot.enable_turn_on_current_interaction(
            t_a_us,
            t_search_hi,
            t_b_us,
            hb0,
            ha0,
            _on_turn_on_current_change,
        )
        if restored is None:
            self._show_stored_metric_status("开通", "开通电流")

    def _crosstalk_extrema_cursor_window(
        self,
        index_interval: tuple[int, int],
        vge_other: np.ndarray,
    ) -> tuple[float, float] | None:
        """Return the narrowest window containing the opposite-gate max and min.

        2026-11-19（R-XT）：本 helper 已不在默认链路上（默认改为
        _crosstalk_event_bracket_window → _crosstalk_extrema_pad_window），
        仅作为历史口径与被单测直接引用的最小包络实现保留。

        The crosstalk value is defined over the complete section interval, but
        the default vertical cursors should show where that opposite-gate
        range is actually reached.  Keeping the search interval and the
        display cursor interval separate lets the view become readable without
        changing the extracted max/min values.  The same helper is used by
        turn-off and turn-on crosstalk so their cursor semantics cannot drift.
        """

        if self.bundle is None or len(self.bundle.t) == 0:
            return None
        t = np.asarray(self.bundle.t, dtype=float)
        # Extraction uses [i0, i1), not an inclusive, time-roundtripped
        # window.  Including i1 could select an extremum from the next event.
        i0 = max(0, int(index_interval[0]))
        i1 = min(len(t), len(vge_other), int(index_interval[1]))
        values = np.asarray(vge_other[i0:i1], dtype=float)
        if values.size < 2 or not np.all(np.isfinite(values)):
            return None
        vmax, vmin = float(np.max(values)), float(np.min(values))
        if vmax == vmin:
            return None
        # Quantized plateaus may reach the same raw extreme more than once.
        # The closest opposite extrema are adjacent in their merged time order.
        extrema = np.flatnonzero((values == vmax) | (values == vmin))
        opposite = values[extrema[:-1]] != values[extrema[1:]]
        gaps = np.where(opposite, np.diff(t[i0 + extrema]), np.inf)
        pair = int(np.argmin(gaps))
        a_us = float(t[i0 + extrema[pair]] * 1e6)
        b_us = float(t[i0 + extrema[pair + 1]] * 1e6)
        # 2026-11-18 (P2-2): 两个极值时刻可能只差 22~35ns，两光标几乎重合。
        # 用共享 helper 的最小跨度能力把默认窗口撑到 ≥50ns（按 dt 取整），
        # 仍夹在事件段内；事件段内 max/min 本就是该段全局极值，故数值中性。
        dt_s = float(getattr(self.bundle, "dt", 0.0) or 0.0)
        if dt_s <= 0.0 and len(t) > 1:
            dt_s = float(t[1] - t[0])
        dt_us = max(dt_s, 1e-15) * 1e6
        min_span_us = max(50e-3, dt_us)
        span_us = abs(b_us - a_us)
        if span_us < min_span_us:
            seg_lo_us = float(t[i0] * 1e6)
            seg_hi_us = float(t[i1 - 1] * 1e6)
            half = 0.5 * min_span_us
            centre = 0.5 * (a_us + b_us)
            lo_us = centre - half
            hi_us = centre + half
            if lo_us < seg_lo_us:
                hi_us += seg_lo_us - lo_us
                lo_us = seg_lo_us
            if hi_us > seg_hi_us:
                lo_us -= hi_us - seg_hi_us
                hi_us = seg_hi_us
            lo_us = max(seg_lo_us, lo_us)
            hi_us = min(seg_hi_us, hi_us)
            # 光标必须落在原始采样时刻上（audit 与拖动都按采样点判定）；
            # 取整后若不足最小跨度，再按采样步长向两侧补齐（仍夹在事件段内）。
            lo_idx = max(i0, int(np.searchsorted(t, lo_us * 1e-6, side="left")))
            hi_idx = min(
                i1 - 1,
                max(lo_idx, int(np.searchsorted(t, hi_us * 1e-6, side="right")) - 1),
            )
            for _ in range(8):
                if abs(float(t[hi_idx] - t[lo_idx]) * 1e6) >= min_span_us:
                    break
                if hi_idx + 1 < i1:
                    hi_idx += 1
                elif lo_idx - 1 >= i0:
                    lo_idx -= 1
                else:
                    break
            lo_us = float(t[lo_idx] * 1e6)
            hi_us = float(t[hi_idx] * 1e6)
            a_us = min(lo_us, a_us)
            b_us = max(hi_us, b_us)
        return (float(a_us), float(b_us))

    def _crosstalk_drive_swing(self) -> float:
        """门极驱动摆幅：把 τ 归一化到门极电压量级（跨 100V~915V 工况）。

        对管 Vge 在多数工况下整段停在低电平，自身极差不能当量程尺度；
        这里取同侧/对管两条门极通道中较大的 p99.5-p0.5 作为驱动摆幅。
        """

        if self.bundle is None or self.profile is None:
            return 0.0
        swings: list[float] = []
        for channel in (
            getattr(self.profile, "vge", None),
            getattr(self.profile, "vge_other", None),
        ):
            if not channel:
                continue
            try:
                raw = np.asarray(self.bundle.get(channel), dtype=float)
            except (KeyError, ValueError):
                continue
            finite = raw[np.isfinite(raw)]
            if finite.size < 8:
                continue
            swings.append(
                float(np.percentile(finite, 99.5) - np.percentile(finite, 0.5))
            )
        return max(swings) if swings else 0.0

    def _crosstalk_sustained_event_region(
        self,
        values: np.ndarray,
        dt: float,
        swing_scale: float = 0.0,
    ) -> tuple[int, int, int] | None:
        """返回对管 Vge 的持续扰动区 (起点, 终点, 段数)，索引为段内相对索引。

        2026-11-19（R-XT）：扰动区 = 连续 >=2ns 且 |v-段中位数| > τ 的采样段，
        τ = max(4σ_MAD, 6·LSB, 1.5%·全记录 swing)。单采样尖峰不算事件主体，
        因此“事件起点/落点”不会被尖峰拖走，也不会退化成整个事件段。
        """

        n = int(values.size)
        if n < 8 or dt <= 0.0:
            return None
        finite = values[np.isfinite(values)]
        if finite.size < 8:
            return None
        base = float(np.median(finite))
        mad = float(np.median(np.abs(finite - base)))
        sigma = 1.4826 * mad
        diffs = np.abs(np.diff(np.unique(finite)))
        lsb = float(np.median(diffs)) if diffs.size else 0.0
        swing = float(swing_scale)
        if not np.isfinite(swing) or swing <= 0.0:
            swing = float(np.ptp(finite))
        tau = max(4.0 * sigma, 6.0 * lsb, 0.015 * abs(swing))
        if not np.isfinite(tau) or tau <= 0.0:
            return None
        mask = np.abs(values - base) > tau
        hold = max(1, int(round(2e-9 / dt)))
        runs: list[tuple[int, int]] = []
        index = 0
        while index < n:
            if not mask[index]:
                index += 1
                continue
            end = index
            while end + 1 < n and mask[end + 1]:
                end += 1
            if end - index + 1 >= hold:
                runs.append((index, end))
            index = end + 1
        if not runs:
            return None
        return int(runs[0][0]), int(runs[-1][1]), len(runs)

    def _crosstalk_event_bracket_window(
        self,
        index_interval: tuple[int, int],
        vge_other: np.ndarray,
    ) -> tuple[float, float] | None:
        """默认串扰 A/B：统一「事件起点 → 事件落点」，并把段内极值包进去。

        2026-11-19（R-XT，取代 v28 的“前态平静块 / 事后收敛窗”）：
        * 持续扰动区 = 连续 >=2ns 且 |v| 超过 τ 的采样段（见
          _crosstalk_sustained_event_region）；
        * A = 区起点 - guard、B = 区终点 + guard，
          guard = clamp(2%·事件段长, 20ns, 100ns)，按 dt 取整落在原始采样上；
        * 尾窗 max(500ns, 10×区宽) 内的单采样极值继续外扩 A/B，保证
          A <= 段内最早极值、B >= 段内最晚极值（用户 #5）；
        * 区不可分离（过宽 / 段数 >8 / 无持续扰动）时退化为
          _crosstalk_extrema_pad_window 的「极值 ±guard」括号，
          绝不把光标直接立在极值采样点上。
        完整事件段仍负责 max/min 取值与数值口径：本 helper 只产出显示时刻。
        """

        if self.bundle is None or len(self.bundle.t) == 0:
            return None
        t = np.asarray(self.bundle.t, dtype=float)
        i0 = max(0, int(index_interval[0]))
        i1 = min(len(t), len(vge_other), int(index_interval[1]))
        values = np.asarray(vge_other[i0:i1], dtype=float)
        n = int(values.size)
        if n < 16 or not np.all(np.isfinite(values)):
            return None
        vmax = float(np.max(values))
        vmin = float(np.min(values))
        if vmax == vmin:
            return None
        dt = float(getattr(self.bundle, "dt", 0.0) or 0.0)
        if dt <= 0.0 and len(t) > 1:
            dt = float(t[1] - t[0])
        if dt <= 0.0:
            return None

        region = self._crosstalk_sustained_event_region(
            values, dt, self._crosstalk_drive_swing()
        )
        if region is None:
            return None
        region_lo, region_hi, run_count = region
        event_ns = float(n - 1) * dt * 1e9
        guard_ns = min(100.0, max(20.0, 0.02 * event_ns))

        def _samples(ns: float) -> int:
            return max(1, int(round(ns * 1e-9 / dt)))

        event_width_ns = float(region_hi - region_lo) * dt * 1e9
        separable = (
            event_width_ns <= 0.30 * max(event_ns, 1e-9) and run_count <= 64
        )
        if not separable:
            return self._crosstalk_extrema_pad_window(index_interval, vge_other)

        guard = _samples(guard_ns)
        a_idx = region_lo - guard
        b_idx = region_hi + guard

        tail = max(_samples(500.0), 10 * (region_hi - region_lo + 1))
        ext_max = int(np.argmax(values))
        ext_min = int(np.argmin(values))
        for extremum in (ext_max, ext_min):
            if extremum < a_idx and extremum >= region_lo - tail:
                a_idx = extremum - guard
            if extremum > b_idx and extremum <= region_hi + tail:
                b_idx = extremum + guard

        # 硬保证：两光标分别覆盖段内最早/最晚极值，并夹在事件段内。
        # 2026-11-19（验收）：不得“立在极值采样点”上——要求严格外侧偏移
        # max(1 采样, 20ns)，只在事件段边界不允许时退化为贴边。
        earliest_ext = min(ext_max, ext_min)
        latest_ext = max(ext_max, ext_min)
        outside_pad = max(1, _samples(20.0))
        a_idx = min(a_idx, earliest_ext - min(outside_pad, earliest_ext))
        b_idx = max(b_idx, latest_ext + min(outside_pad, (n - 1) - latest_ext))
        a_idx = max(0, a_idx)
        b_idx = min(n - 1, b_idx)
        min_span_n = max(1, _samples(min(100.0, event_ns)))
        if b_idx - a_idx < min_span_n:
            grow = min_span_n - (b_idx - a_idx)
            add_lo = min(a_idx, (grow + 1) // 2)
            a_idx -= add_lo
            b_idx = min(n - 1, b_idx + (grow - add_lo))
            if b_idx - a_idx < min_span_n:
                a_idx = max(0, b_idx - min_span_n)
        if not (0 <= a_idx < b_idx <= n - 1):
            return None
        return (float(t[i0 + a_idx] * 1e6), float(t[i0 + b_idx] * 1e6))

    def _crosstalk_extrema_pad_window(
        self,
        index_interval: tuple[int, int],
        vge_other: np.ndarray,
    ) -> tuple[float, float] | None:
        """退化回退：段内极值 ±20ns 括号（至少 50ns），不“立在极值上”。"""

        if self.bundle is None or len(self.bundle.t) == 0:
            return None
        t = np.asarray(self.bundle.t, dtype=float)
        i0 = max(0, int(index_interval[0]))
        i1 = min(len(t), len(vge_other), int(index_interval[1]))
        values = np.asarray(vge_other[i0:i1], dtype=float)
        n = int(values.size)
        if n < 4 or not np.all(np.isfinite(values)):
            return None
        dt = float(getattr(self.bundle, "dt", 0.0) or 0.0)
        if dt <= 0.0 and len(t) > 1:
            dt = float(t[1] - t[0])
        if dt <= 0.0:
            return None
        # 严格外侧偏移：max(1 采样, 20ns)，夹在事件段内。
        guard = max(1, int(round(20e-9 / dt)))
        section_ns = float(n - 1) * dt * 1e9
        min_span_n = max(guard, int(round(min(100.0, section_ns) * 1e-9 / dt)))
        extrema = (int(np.argmax(values)), int(np.argmin(values)))
        a_idx = max(0, min(extrema) - min(guard, min(extrema)))
        b_idx = min(
            n - 1, max(extrema) + min(guard, (n - 1) - max(extrema))
        )
        if b_idx - a_idx < min_span_n:
            grow = min_span_n - (b_idx - a_idx)
            add_lo = min(a_idx, (grow + 1) // 2)
            a_idx -= add_lo
            b_idx = min(n - 1, b_idx + (grow - add_lo))
            if b_idx - a_idx < min_span_n:
                a_idx = max(0, b_idx - min_span_n)
        if not (0 <= a_idx < b_idx <= n - 1):
            return None
        return (float(t[i0 + a_idx] * 1e6), float(t[i0 + b_idx] * 1e6))

    def _crosstalk_enforce_strict_outside(
        self,
        index_interval: tuple[int, int],
        vge_other: np.ndarray,
        window: tuple[float, float],
    ) -> tuple[float, float]:
        """最终不变量：A 严格在段内最早极值前 ≥max(1采样,20ns)，B 反之。

        2026-11-19（验收 #5）：任何 helper 路径（包络/退化括号）产出的窗口都在
        这里统一复核一次，保证“不得立在极值采样点上”不是某条分支的巧合。
        """

        if self.bundle is None:
            return window
        t = np.asarray(self.bundle.t, dtype=float)
        i0 = max(0, int(index_interval[0]))
        i1 = min(len(t), len(vge_other), int(index_interval[1]))
        values = np.asarray(vge_other[i0:i1], dtype=float)
        n = int(values.size)
        if n < 4 or not np.all(np.isfinite(values)):
            return window
        dt = float(getattr(self.bundle, "dt", 0.0) or 0.0)
        if dt <= 0.0 and len(t) > 1:
            dt = float(t[1] - t[0])
        if dt <= 0.0:
            return window
        pad = max(1, int(round(20e-9 / dt)))
        earliest = min(int(np.argmax(values)), int(np.argmin(values)))
        latest = max(int(np.argmax(values)), int(np.argmin(values)))
        a_idx = int(np.searchsorted(t, float(window[0]) * 1e-6, side="left"))
        b_idx = int(np.searchsorted(t, float(window[1]) * 1e-6, side="left"))
        a_idx = max(i0, min(a_idx, i0 + n - 1))
        b_idx = max(i0, min(b_idx, i0 + n - 1))
        a_rel = a_idx - i0
        b_rel = b_idx - i0
        a_rel = min(a_rel, earliest - min(pad, earliest))
        b_rel = max(b_rel, latest + min(pad, (n - 1) - latest))
        if not (0 <= a_rel < b_rel <= n - 1):
            return window
        return (float(t[i0 + a_rel] * 1e6), float(t[i0 + b_rel] * 1e6))

    def _enable_crosstalk_interaction(self, section: str) -> None:
        """串扰电压：A/B 卡对管 Vge 极值时刻，Ha/Hb 锁定极值电平。"""
        self._active_slope_param = None
        if (
            self.bundle is None
            or self.result is None
            or self.result.segments is None
        ):
            return
        name = "串扰电压"
        interval = self._parameter_interval_us(section, name)
        if interval is None:
            return
        t = self.bundle.t
        dt = self.bundle.dt
        vge_other = self.bundle.get(self.profile.vge_other)
        index_interval = (
            self.result.segments.turn_off
            if section == "关断过程"
            else self.result.segments.turn_on
        )

        def _idx_from_t_us(t_us: float) -> int:
            ts = t_us * 1e-6
            idx = int(np.searchsorted(t, ts, side="left"))
            # A cursor placed at t[idx] * 1e6 must still include that exact
            # sample if the conversion back to seconds rounded upwards.
            if idx > 0 and float(t[idx - 1] * 1e6) == float(t_us):
                idx -= 1
            return max(0, min(idx, len(t) - 1))

        def _show_interval_values(ta: float, tb: float) -> None:
            cs = self.result.turn_off if section == "关断过程" else self.result.turn_on
            # Display the authoritative result directly.  Plot decimation and
            # cursor-window rounding must never redefine these physical levels.
            self.wave_plot.set_interval_minmax_horizontal(
                float(cs.crosstalk_vmin),
                float(cs.crosstalk_vmax),
                channel="vge_other",
                lock_horizontal=True,
            )
            i0, i1 = _idx_from_t_us(ta), _idx_from_t_us(tb)
            values = vge_other[i0 : i1 + 1]
            if values.size and np.all(np.isfinite(values)):
                peak_idx = i0 + int(np.argmax(values))
                if float(vge_other[peak_idx]) == float(cs.crosstalk_vmax):
                    self.wave_plot.set_cursor_auxiliary_point(
                        "vge_other", float(t[peak_idx] * 1e6), float(cs.crosstalk_vmax)
                    )
                else:
                    self.wave_plot.clear_cursor_auxiliary_guides()
            else:
                self.wave_plot.clear_cursor_auxiliary_guides()
            disp = f"{cs.crosstalk_vmax:.2f}/{cs.crosstalk_vmin:.2f}"
            self.result_table.set_value_text(section, name, disp)
            self.statusBar().showMessage(
                f"{section}-串扰电压 交互窗口: {ta:.3f}us ~ {tb:.3f}us | "
                f"max={cs.crosstalk_vmax:.2f} V, min={cs.crosstalk_vmin:.2f} V"
            )

        def _on_interval_change(t0_us: float, t1_us: float) -> None:
            ta, tb = min(t0_us, t1_us), max(t0_us, t1_us)
            i0, i1 = _idx_from_t_us(ta), _idx_from_t_us(tb)
            vmax, vmin = crosstalk_extrema(vge_other, i0, i1 + 1, dt)
            cs = self.result.turn_off if section == "关断过程" else self.result.turn_on
            cs.crosstalk_vmax = float(vmax)
            cs.crosstalk_vmin = float(vmin)
            cs.crosstalk_v = float(vmax)
            self._touch_manual_waveform_source()
            self._manual_intervals[(section, name)] = (ta, tb)
            _show_interval_values(ta, tb)

        restored = self._manual_intervals.get((section, name))
        if restored is None:
            # 2026-11-19（v28）：默认 A/B 改为「事件包络」——包住对管 Vge 的
            # 起止过程，max/min 仍由完整事件段搜索（数值不变）。旧的“两光标
            # 立在 max/min 采样点上”作为回退，退化数据时再退到完整事件段。
            cursor_interval = (
                self._crosstalk_event_bracket_window(index_interval, vge_other)
                or self._crosstalk_extrema_pad_window(index_interval, vge_other)
                or interval
            )
        else:
            cursor_interval = restored
        if restored is None:
            cursor_interval = self._crosstalk_enforce_strict_outside(
                index_interval, vge_other, cursor_interval
            )
        t0_us, t1_us = cursor_interval
        if restored is None:
            self._focus_switching_local_view(
                section, t0_us, t1_us, name=name
            )
        self.wave_plot.enable_crosstalk_interaction(
            start_t_us=t0_us,
            end_t_us=t1_us,
            on_change=_on_interval_change,
        )
        # Entering or restoring a card is not a manual edit.  Only the release
        # callback above may recalculate or persist a new measurement window.
        _show_interval_values(t0_us, t1_us)

    def _enable_short_circuit_current_interaction(self, name: str) -> None:
        """短路 Imax/Tsc：默认按短路规范布置，手动拖动时横纵光标独立。"""
        self._active_slope_param = None
        if (
            self.bundle is None
            or self.result is None
            or self.result.segments is None
            or not self.result.short_circuit_mode
        ):
            return
        if name not in {"短路电流Imax", "短路时间Tsc"}:
            return
        cursors = (
            self._short_circuit_tsc_cursors()
            if name == "短路时间Tsc"
            else self._short_circuit_ic_default_cursors()
        )
        if cursors is None:
            return
        t_a_us, t_b_us, hb, ha = cursors
        key = ("短路过程", name)
        restored_state = (
            self._manual_short_current.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        restored = self._manual_intervals.get(key)
        if restored_state is not None:
            t_a_us, t_b_us, hb, ha = restored_state
        elif restored is not None:
            t_a_us, t_b_us = restored
        t = self.bundle.t
        gate0, gate1 = self.result.segments.turn_off
        s0 = float(t[max(0, min(int(gate0), len(t) - 1))] * 1e6)
        s1 = float(t[max(0, min(int(gate1), len(t) - 1))] * 1e6)

        def _on_change(
            cur_a_us: float,
            cur_b_us: float,
            cur_hb: float,
            cur_ha: float,
        ) -> None:
            ta, tb = min(float(cur_a_us), float(cur_b_us)), max(
                float(cur_a_us), float(cur_b_us)
            )
            self._touch_manual_waveform_source()
            self._manual_intervals[key] = (ta, tb)
            self._manual_short_current[key] = (
                float(cur_a_us),
                float(cur_b_us),
                float(cur_hb),
                float(cur_ha),
            )
            sc = self.result.short_circuit
            if name == "短路电流Imax":
                sc.ic_max = float(cur_ha)
                self.result.idc = float(cur_ha)
                self.result.idc_set = float(cur_ha)
                # The detected Imax report condition must follow the final
                # hand-adjusted measurement as well as the result/table.  The
                # picture sheet prefers this explicit snapshot over sc.ic_max.
                self._apply_detected_short_imax(self.result)
                self.result_table.set_metric_value("短路过程", name, float(cur_ha))
                self.statusBar().showMessage(
                    f"短路过程-短路电流Imax: Hb={cur_hb:.3f}A, "
                    f"A={ta:.3f}us, B={tb:.3f}us, Imax={cur_ha:.3f}A"
                )
                return
            dur_us = max(0.0, tb - ta)
            sc.tsc = float(dur_us)
            sc.tsc_start_us = ta
            sc.tsc_end_us = tb
            sc.tsc_range = self.cfg.short_circuit_tsc_range or sc.tsc_range
            self.result_table.set_metric_value("短路过程", name, dur_us)
            self.statusBar().showMessage(
                f"短路过程-短路时间Tsc: {sc.tsc_range or '0%-0%'}, "
                f"Hb={cur_hb:.3f}A, A={ta:.3f}us, B={tb:.3f}us, Tsc={dur_us:.3f}us"
            )

        self.wave_plot.enable_short_current_interaction(
            search_t0_us=s0,
            search_t1_us=s1,
            t_a_us=t_a_us,
            t_b_us=t_b_us,
            hb=hb,
            ha=ha,
            on_change=_on_change,
            channel="ic",
            emit_result_on_enter=restored_state is not None or restored is not None,
        )
        if restored_state is None and restored is None:
            self._show_stored_metric_status("短路过程", name)

    def _enable_generic_parameter_interaction(self, section: str, name: str) -> None:
        self._active_slope_param = None
        if self.bundle is None or self.result is None:
            return
        if (
            self.result.short_circuit_mode
            and section == "短路过程"
            and name in {"短路电流Imax", "短路时间Tsc"}
        ):
            self._enable_short_circuit_current_interaction(name)
            return
        interval = self._parameter_interval_us(section, name)
        if interval is None:
            self.wave_plot.clear_parameter_cursor_context()
            return
        t = self.bundle.t
        is_short_circuit_param = (
            self.result.short_circuit_mode and section == "短路过程"
        )
        short_energy_names = {"短路能量Esc_本管", "短路能量Esc_对管"}
        short_vpeak_roles = {
            "应力Vpeak_本管": (self.profile.vce, self.profile.vge),
            "应力Vpeak_对管": (self.profile.v_diode, self.profile.vge),
        }
        is_short_energy_param = is_short_circuit_param and name in short_energy_names
        short_vpeak_role = short_vpeak_roles.get(name) if is_short_circuit_param else None
        is_short_desat_param = is_short_circuit_param and name == "Desat动作时间"
        _MAX_INTERVAL_NAMES = {
            "Ic_off_max",
            "Vce_off_max",
            "Ic_on_max",
            "Vce_on_max",
            "Vrr",
            "应力Vpeak_本管",
            "应力Vpeak_对管",
        }
        dpt_extreme_names = {
            "Ic_off_max",
            "Vce_off_max",
            "Ic_on_max",
            "Vce_on_max",
            "Vrr",
        }

        def _idx_from_t_us(t_us: float) -> int:
            ts = t_us * 1e-6
            idx = int(np.searchsorted(t, ts, side="left"))
            return max(0, min(idx, len(t) - 1))

        def _on_interval_change(t0_us: float, t1_us: float) -> None:
            i0 = _idx_from_t_us(min(t0_us, t1_us))
            i1 = _idx_from_t_us(max(t0_us, t1_us))
            if i1 <= i0 + 1:
                return
            val = self._recompute_param_from_interval(section, name, i0, i1)
            if val is None:
                return
            # 记住用户手动调整的区间，下次点击该参数时恢复。跨通道
            # IEC 时间参数的 A/B 是语义端点（例如 A=Vge10、B=Ic10），
            # 即使物理时间倒序也不能交换字母含义。
            self._touch_manual_waveform_source()
            if (section, name) in self._IEC_TIMING_PARAMS:
                self._manual_intervals[(section, name)] = (
                    float(t0_us),
                    float(t1_us),
                )
            else:
                self._manual_intervals[(section, name)] = (
                    min(t0_us, t1_us),
                    max(t0_us, t1_us),
                )
            manual_extreme = (
                self._manual_extreme_values.get((section, name))
                if name in dpt_extreme_names
                and self._manual_cursors_apply_to_current_waveform()
                else None
            )
            manual_references = (
                self._manual_extreme_references.get((section, name))
                if name in dpt_extreme_names
                and self._manual_cursors_apply_to_current_waveform()
                else None
            )
            if manual_extreme is not None:
                # A/B defines the automatic search window, but a hand-set Ha
                # remains authoritative until the explicit reset boundary.
                self._store_extreme_metric_value(section, name, manual_extreme[1])
                val = float(manual_extreme[1])
            ta, tb = min(t0_us, t1_us), max(t0_us, t1_us)
            if is_short_energy_param:
                marker = self._short_circuit_energy_peak_marker(name, i0, i1)
                if marker is not None:
                    peak_y, peak_channel = marker
                    self.wave_plot.set_interval_peak_horizontal(
                        float(peak_y),
                        channel=peak_channel,
                        t0_us=ta,
                        t1_us=tb,
                    )
                cursors = self._short_circuit_ic_default_cursors()
                if cursors is not None:
                    _ta, _tb, hb, _ha = cursors
                    self.wave_plot.set_interval_base_horizontal(hb, channel="ic")
            elif short_vpeak_role is not None:
                voltage_channel, gate_channel = short_vpeak_role
                peak_y = self._peak_y_for_param(section, name, i0, i1)
                if peak_y is not None:
                    self.wave_plot.set_interval_peak_horizontal(
                        float(peak_y),
                        channel=self._channel_for_param(section, name),
                        t0_us=ta,
                        t1_us=tb,
                    )
                cursors = self._short_circuit_vpeak_default_context(
                    voltage_channel,
                    gate_channel=gate_channel,
                )
                if cursors is not None:
                    self.wave_plot.set_interval_base_horizontal(
                        cursors.hb_a,
                        channel=cursors.boundary_source,
                    )
            elif is_short_desat_param:
                cursors = self._short_circuit_desat_default_cursors()
                desat_channel = self._short_circuit_desat_channel()
                if cursors is not None and desat_channel is not None:
                    _ta, _tb, hb, ha = cursors
                    self.wave_plot.set_interval_peak_horizontal(
                        ha,
                        channel=desat_channel,
                        t0_us=ta,
                        t1_us=tb,
                    )
                    self.wave_plot.set_interval_base_horizontal(hb, channel=desat_channel)
            else:
                if name in _MAX_INTERVAL_NAMES:
                    self._set_extreme_horizontal_lines(
                        section,
                        name,
                        i0,
                        i1,
                        ta,
                        tb,
                        primary_override=(
                            manual_extreme[0]
                            if manual_extreme is not None
                            else None
                        ),
                        secondary_override=(
                            manual_references[1]
                            if manual_references is not None
                            else None
                        ),
                    )
                else:
                    peak_y = self._peak_y_for_param(section, name, i0, i1)
                    if peak_y is not None:
                        self.wave_plot.set_interval_peak_horizontal(
                            float(peak_y),
                            channel=self._channel_for_param(section, name),
                            t0_us=ta,
                            t1_us=tb,
                            use_abs_peak=name in {"Ic_off_max", "Ic_on_max"},
                        )
            if section == "关断过程" and name in {"Ic_off_max", "Vce_off_max"} and self.result is not None:
                cur = (
                    self.result.turn_off.ic_off_max
                    if name == "Ic_off_max"
                    else self.result.turn_off.vce_off_max
                )
                self.statusBar().showMessage(
                    f"{section}-{name}: A/B=峰值左右各300ns的取值区间"
                    f" [{t0_us:.3f},{t1_us:.3f}]us | {name}={cur:.3f}"
                )
                return
            if section == "开通" and name in {"Ic_on_max", "Vce_on_max"} and self.result is not None:
                cur = (
                    self.result.turn_on.ic_on_max
                    if name == "Ic_on_max"
                    else self.result.turn_on.vce_on_max
                )
                self.statusBar().showMessage(
                    f"{section}-{name}: {_max_interval_status_text(section, name)}"
                    f" [{t0_us:.3f},{t1_us:.3f}]us | {name}={cur:.3f}"
                )
                return
            if isinstance(val, str):
                self.result_table.set_value_text(section, name, val)
                self.statusBar().showMessage(
                    f"{section}-{name} 交互窗口: {t0_us:.3f}us ~ {t1_us:.3f}us, 实时值={val}"
                )
            else:
                self.result_table.set_metric_value(section, name, float(val))
                hint = self._iec_timing_status_hint(section, name)
                spec = f", {hint}" if hint else ""
                self.statusBar().showMessage(
                    f"{section}-{name} 交互窗口: {t0_us:.3f}us ~ {t1_us:.3f}us{spec}, "
                    f"实时值={val:.3f}"
                )

        def _on_horizontal_extreme_change(
            which: str,
            t0_us: float,
            t1_us: float,
            ha_value: float,
            hb_value: float,
        ) -> None:
            ta, tb = min(float(t0_us), float(t1_us)), max(float(t0_us), float(t1_us))
            self._touch_manual_waveform_source()
            self._manual_intervals[(section, name)] = (ta, tb)
            if name in dpt_extreme_names:
                self._manual_extreme_references[(section, name)] = (
                    float(ha_value),
                    float(hb_value),
                )
            if which == "hb":
                reference_name = (
                    "关断后电流 Base 稳定值"
                    if section == "关断过程" and name == "Ic_off_max"
                    else "对应波形稳定平台参考"
                )
                self.statusBar().showMessage(
                    f"{section}-{name}: Hb={hb_value:.3f} 为{reference_name}，"
                    "不改参数值；已保存当前 Ha/Hb"
                )
                return
            if which != "ha":
                return
            metric_value = self._metric_value_from_extreme_line(section, name, ha_value)
            self._manual_extreme_values[(section, name)] = (
                float(ha_value),
                float(metric_value),
            )
            self._store_extreme_metric_value(section, name, float(metric_value))
            self.statusBar().showMessage(
                f"{section}-{name}: 手动 Ha={ha_value:.3f}，"
                f"{name}={metric_value:.3f}（A/B 不跟随）"
            )

        # 若该参数此前手动调整过，恢复手动区间而非默认窗口
        restored = self._manual_intervals.get((section, name))
        manual_extreme = (
            self._manual_extreme_values.get((section, name))
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        manual_references = (
            self._manual_extreme_references.get((section, name))
            if name in dpt_extreme_names
            and self._manual_cursors_apply_to_current_waveform()
            else None
        )
        t0_us, t1_us = restored if restored is not None else interval
        if (
            not is_short_circuit_param
            and manual_extreme is None
            and restored is None
        ):
            self._focus_switching_local_view(
                section, t0_us, t1_us, name=name
            )
        cursor_a_channel, cursor_b_channel = (
            self._cursor_endpoint_channels_for_param(section, name)
        )
        self.wave_plot.enable_interval_interaction(
            start_t_us=t0_us,
            end_t_us=t1_us,
            on_change=_on_interval_change,
            mode=(
                "semantic_interval"
                if (section, name) in self._IEC_TIMING_PARAMS
                else "interval"
            ),
            channel=self._channel_for_param(section, name),
            a_channel=cursor_a_channel,
            b_channel=cursor_b_channel,
            on_horizontal_change=(
                _on_horizontal_extreme_change if name in _MAX_INTERVAL_NAMES else None
            ),
            show_horizontal_peak=name
            in {
                "Ic_off_max",
                "Vce_off_max",
                "Ic_on_max",
                "Vce_on_max",
                "Vrr",
                "短路能量Esc_本管",
                "应力Vpeak_本管",
                "短路能量Esc_对管",
                "应力Vpeak_对管",
                "Desat动作时间",
            },
        )
        # IEC 时间参数：点击仅对齐 A/B 光标；拖动 A/B 时由 on_change 重算并联动
        if (section, name) in self._IEC_TIMING_PARAMS:
            self._refresh_iec_timing_status(section, name, t0_us, t1_us)
        elif restored is not None and manual_extreme is None:
            _on_interval_change(t0_us, t1_us)
        elif manual_extreme is not None:
            self._store_extreme_metric_value(section, name, manual_extreme[1])
            self.statusBar().showMessage(
                f"{section}-{name}: 恢复手动 Ha={manual_extreme[0]:.3f}，"
                f"{name}={manual_extreme[1]:.3f}"
            )
        elif name in _MAX_INTERVAL_NAMES:
            stored = self._stored_param_value(section, name)
            if stored is not None:
                self.statusBar().showMessage(
                    f"{section}-{name}: A/B=峰值左右各300ns的取值区间"
                    f" [{t0_us:.3f},{t1_us:.3f}]us | "
                    f"{name}={stored:.3f}（拖动 A/B 后重算）"
                )
        elif name in short_energy_names:
            stored = self._stored_param_value(section, name)
            if stored is not None:
                self.statusBar().showMessage(
                    f"{section}-{name} 积分窗口: [{t0_us:.3f},{t1_us:.3f}]us | "
                    f"{name}={stored:.3f}（拖动 A/B 后重算）"
                )
        # 进入模式布置峰值横线（首次点击用 extract 结果，不重算）
        i0 = int(np.searchsorted(t, min(t0_us, t1_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t0_us, t1_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0 + 1, min(i1, len(t) - 1))
        ta, tb = min(t0_us, t1_us), max(t0_us, t1_us)
        if is_short_energy_param:
            marker = self._short_circuit_energy_peak_marker(name, i0, i1)
            if marker is not None:
                peak_y, peak_channel = marker
                self.wave_plot.set_interval_peak_horizontal(
                    float(peak_y),
                    channel=peak_channel,
                    t0_us=ta,
                    t1_us=tb,
                )
            cursors = self._short_circuit_ic_default_cursors()
            if cursors is not None:
                _ta, _tb, hb, _ha = cursors
                self.wave_plot.set_interval_base_horizontal(hb, channel="ic")
        elif short_vpeak_role is not None:
            voltage_channel, gate_channel = short_vpeak_role
            peak_y = (
                float(manual_extreme[0])
                if manual_extreme is not None
                else self._peak_y_for_param(section, name, i0, i1)
            )
            if peak_y is not None:
                self.wave_plot.set_interval_peak_horizontal(
                    float(peak_y),
                    channel=self._channel_for_param(section, name),
                    t0_us=ta if manual_extreme is None else None,
                    t1_us=tb if manual_extreme is None else None,
                )
            cursors = self._short_circuit_vpeak_default_context(
                voltage_channel,
                gate_channel=gate_channel,
            )
            if cursors is not None:
                self.wave_plot.set_interval_base_horizontal(
                    cursors.hb_a,
                    channel=cursors.boundary_source,
                )
        elif is_short_desat_param:
            cursors = self._short_circuit_desat_default_cursors()
            desat_channel = self._short_circuit_desat_channel()
            if cursors is not None and desat_channel is not None:
                _ta, _tb, hb, ha = cursors
                self.wave_plot.set_interval_peak_horizontal(
                    ha,
                    channel=desat_channel,
                    t0_us=ta,
                    t1_us=tb,
                )
                self.wave_plot.set_interval_base_horizontal(hb, channel=desat_channel)
        else:
            if name in _MAX_INTERVAL_NAMES:
                used_stable_default = (
                    restored is None
                    and manual_extreme is None
                    and manual_references is None
                    and self._set_default_extreme_horizontal_lines(section, name)
                )
                if not used_stable_default:
                    self._set_extreme_horizontal_lines(
                        section,
                        name,
                        i0,
                        i1,
                        ta,
                        tb,
                        primary_override=manual_extreme[0]
                        if manual_extreme is not None
                        else None,
                        secondary_override=manual_references[1]
                        if manual_references is not None
                        else None,
                    )
            else:
                peak_y = self._peak_y_for_param(section, name, i0, i1)
                if peak_y is not None:
                    self.wave_plot.set_interval_peak_horizontal(
                        float(peak_y),
                        channel=self._channel_for_param(section, name),
                        t0_us=ta,
                        t1_us=tb,
                        use_abs_peak=name in {"Ic_off_max", "Ic_on_max"},
                    )
        if name in _MAX_INTERVAL_NAMES:
            if manual_extreme is not None:
                self.statusBar().showMessage(
                    f"{section}-{name}: 已恢复手动 Ha={manual_extreme[0]:.3f}，"
                    f"{name}={manual_extreme[1]:.3f}；Hb 为对应波形稳定平台参考"
                )
            else:
                reference = self._default_extreme_reference(section, name)
                hb_text = "" if reference is None else f"，Hb={reference:.3f}"
                self.statusBar().showMessage(
                    f"{section}-{name}: {_max_interval_status_text(section, name)}"
                    f"（数值取窗内最大值）；Ha=峰值{hb_text}"
                    f"{self._turn_on_vce_on_max_degrade_note(section, name)}"
                )
        elif name in short_energy_names:
            self.statusBar().showMessage(
                f"{section}-{name} 积分窗口模式：拖动两根纵向光标，实时积分"
            )
        elif section == "短路过程":
            self._show_stored_metric_status(section, name)

    def _recompute_param_from_interval(
        self, section: str, name: str, i0: int, i1: int
    ) -> float | str | None:
        if self.bundle is None or self.result is None:
            return None
        if self._metric_unavailable(section, name):
            return None
        t = self.bundle.t
        dt = self.bundle.dt
        from dpt_extractor.models.waveform import (
            bundle_reverse_recovery_current,
            bundle_total_current,
        )

        vce = self.bundle.get(self.profile.vce)
        ic = bundle_total_current(self.bundle, self.profile)
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        v_diode = self.bundle.maybe_get(self.profile.v_diode)
        vge_other = self.bundle.maybe_get(self.profile.vge_other)
        dur_ns = max(0.0, (t[i1] - t[i0]) * 1e9)

        if section == "短路过程":
            sc = self.result.short_circuit
            dur_us = max(0.0, (t[i1] - t[i0]) * 1e6)
            if name == "短路电流Imax":
                val = float(np.max(ic[i0 : i1 + 1]))
                sc.ic_max = val
                self.result.idc = val
                self.result.idc_set = val
                self.result_table.set_metric_value(section, name, val)
                return val
            if name == "短路时间Tsc":
                sc.tsc = dur_us
                sc.tsc_start_us = float(t[i0] * 1e6)
                sc.tsc_end_us = float(t[i1] * 1e6)
                self.result_table.set_metric_value(section, name, dur_us)
                return dur_us
            if name == "短路能量Esc_本管":
                val, source = short_circuit_energy_value(
                    self.bundle,
                    self.profile,
                    i0,
                    i1,
                    other=False,
                    math_channel=sc.energy_dut_channel or None,
                )
                if not np.isfinite(val):
                    return None
                sc.esc_dut = val
                sc.energy_dut_channel = source
                self.result_table.set_metric_value(section, name, val)
                return val
            if name == "应力Vpeak_本管":
                val = float(np.max(vce[i0 : i1 + 1]))
                sc.vpeak_dut = val
                self.result_table.set_metric_value(section, name, val)
                return val
            if name == "短路能量Esc_对管":
                val, source = short_circuit_energy_value(
                    self.bundle,
                    self.profile,
                    i0,
                    i1,
                    other=True,
                    math_channel=sc.energy_other_channel or None,
                )
                if not np.isfinite(val):
                    return None
                sc.esc_other = val
                sc.energy_other_channel = source
                self.result_table.set_metric_value(section, name, val)
                return val
            if name == "应力Vpeak_对管":
                if v_diode is None:
                    return None
                val = float(np.max(v_diode[i0 : i1 + 1]))
                sc.vpeak_other = val
                self.result_table.set_metric_value(section, name, val)
                return val
            if name == "Desat动作时间":
                sc.desat_time = dur_us
                if self._short_circuit_desat_default_cursors() is not None:
                    sc.desat_range = "Vdesat阈值"
                self.result_table.set_metric_value(section, name, dur_us)
                return dur_us

        if section == "关断过程":
            if name == "Ic_off_max":
                ic_max = float(np.max(np.abs(ic[i0 : i1 + 1])))
                self.result.turn_off.ic_off_max = ic_max
                self.result_table.set_metric_value("关断过程", "Ic_off_max", ic_max)
                return ic_max
            if name == "Vce_off_max":
                vce_max = float(np.max(vce[i0 : i1 + 1]))
                self.result.turn_off.vce_off_max = vce_max
                self.result_table.set_metric_value("关断过程", "Vce_off_max", vce_max)
                return vce_max
            if name == "dv/dt":
                v = float(dvdt_max(t, vce, i0, i1 + 1, dt, self.cfg))
                self.result.turn_off.dvdt = v
                return v
            if name == "di/dt":
                v = float(didt_max(t, ic, i0, i1 + 1, dt, self.cfg))
                self.result.turn_off.didt = v
                # The generic path retains the automatic coincident Ls window;
                # the dedicated di/dt cursor path supplies its exact crossings.
                self._sync_ls_off()
                return v
            if name == "Ls_off":
                context = self._commutation_inductance_context(
                    "关断过程",
                    float(t[i0]),
                    float(t[i1]),
                    exact_off_interval=True,
                )
                if context is None:
                    return None
                self.result.turn_off.ls_off = float(context.value_nh)
                self.result_table.set_metric_value(
                    "关断过程", "Ls_off", context.value_nh
                )
                return context.value_nh
            if name == "Toff":
                self.result.turn_off.toff = dur_ns
                self._sync_off_time_relations(changed="toff")
                return dur_ns
            if name == "Td_off":
                self.result.turn_off.td_off = dur_ns
                self._sync_off_time_relations(changed="td_off")
                return dur_ns
            if name == "Tf":
                self.result.turn_off.tf = dur_ns
                self._sync_off_time_relations(changed="tf")
                return dur_ns
            if name == "串扰电压":
                if vge_other is None:
                    return None
                vmax, vmin = crosstalk_extrema(vge_other, i0, i1 + 1, dt)
                self.result.turn_off.crosstalk_vmax = float(vmax)
                self.result.turn_off.crosstalk_vmin = float(vmin)
                return f"{vmax:.2f}/{vmin:.2f}"

        if section == "开通":
            if name == "Ic_on_max":
                ic_max = float(np.max(np.abs(ic[i0 : i1 + 1])))
                self.result.turn_on.ic_on_max = ic_max
                self.result_table.set_metric_value("开通", "Ic_on_max", ic_max)
                return ic_max
            if name == "Vce_on_max":
                vce_max = float(np.max(vce[i0 : i1 + 1]))
                self.result.turn_on.vce_on_max = vce_max
                self.result_table.set_metric_value("开通", "Vce_on_max", vce_max)
                return vce_max
            if name == "开通电流":
                from dpt_extractor.metrics.plateau_level import (
                    turn_on_current_baseline_and_plateau,
                )

                _hb, v = turn_on_current_baseline_and_plateau(
                    np.abs(ic[i0 : i1 + 1]), dt
                )
                self.result.turn_on.turn_on_current = float(v)
                self.result_table.set_metric_value("开通", "开通电流", v)
                return v
            if name == "dv/dt":
                v = float(dvdt_max(t, vce, i0, i1 + 1, dt, self.cfg))
                self.result.turn_on.dvdt = v
                return v
            if name == "di/dt":
                v = float(didt_max(t, ic, i0, i1 + 1, dt, self.cfg))
                self.result.turn_on.didt = v
                # The generic path retains the automatic coincident Ls window;
                # the dedicated di/dt cursor path supplies its exact crossings.
                self._sync_ls_on()
                return v
            if name == "Ls_on":
                context = self._commutation_inductance_context(
                    "开通",
                    float(t[i0]),
                    float(t[i1]),
                )
                if context is None:
                    return None
                self.result.turn_on.ls_on = float(context.value_nh)
                self.result_table.set_metric_value(
                    "开通", "Ls_on", context.value_nh
                )
                return context.value_nh
            if name == "Ton":
                self.result.turn_on.ton = dur_ns
                self._sync_on_time_relations(changed="ton")
                return dur_ns
            if name == "Td_on":
                self.result.turn_on.td_on = dur_ns
                self._sync_on_time_relations(changed="td_on")
                return dur_ns
            if name == "Tr":
                self.result.turn_on.tr = dur_ns
                self._sync_on_time_relations(changed="tr")
                return dur_ns
            if name == "串扰电压":
                if vge_other is None:
                    return None
                vmax, vmin = crosstalk_extrema(vge_other, i0, i1 + 1, dt)
                self.result.turn_on.crosstalk_vmax = float(vmax)
                self.result.turn_on.crosstalk_vmin = float(vmin)
                return f"{vmax:.2f}/{vmin:.2f}"

        if section == "反向恢复":
            if name == "Irr":
                v = self._irr_peak_interactive(irr, i0, i1)
                self.result.reverse_recovery.irr = v
                return v
            if name == "Trr":
                self.result.reverse_recovery.trr = dur_ns
                return dur_ns
            if name == "Vrr":
                if v_diode is None:
                    return None
                v = float(np.max(v_diode[i0 : i1 + 1]))
                self.result.reverse_recovery.vrr = v
                return v
            if name == "dv/dt":
                if v_diode is None:
                    return None
                v = float(dvdt_max(t, v_diode, i0, i1 + 1, dt, self.cfg))
                self.result.reverse_recovery.dvdt_max = v
                return v
            if name == "di/dt":
                v = float(didt_max(t, irr, i0, i1 + 1, dt, self.cfg))
                self.result.reverse_recovery.didt_irr = v
                return v

        return None

    def _stored_param_value(self, section: str, name: str) -> float | str | None:
        """首次进入交互时沿用 extract 结果，避免点击参数即重算。"""
        if self.result is None:
            return None
        if self._metric_unavailable(section, name):
            return None
        off = self.result.turn_off
        on = self.result.turn_on
        rr = self.result.reverse_recovery
        if self.result.short_circuit_mode and section == "短路过程":
            sc = self.result.short_circuit
            return {
                "短路电流Imax": sc.ic_max,
                "短路时间Tsc": sc.tsc,
                "短路能量Esc_本管": sc.esc_dut,
                "应力Vpeak_本管": sc.vpeak_dut,
                "短路能量Esc_对管": sc.esc_other,
                "应力Vpeak_对管": sc.vpeak_other,
                "Desat动作时间": sc.desat_time,
            }.get(name)
        if section == "关断过程":
            m = {
                "ΔVce": off.delta_vce,
                "Ic_off_max": off.ic_off_max,
                "Vce_off_max": off.vce_off_max,
                "dv/dt": off.dvdt,
                "di/dt": off.didt,
                "Ls_off": off.ls_off,
                "Toff": off.toff,
                "Td_off": off.td_off,
                "Tf": off.tf,
                "Pmax": off.pmax,
                "Eoff": off.eoff,
            }
            if name == "串扰电压":
                return f"{off.crosstalk_vmax:.6f}/{off.crosstalk_vmin:.6f}"
            return m.get(name)
        if section == "开通":
            m = {
                "ΔVce": on.delta_vce,
                "Ic_on_max": on.ic_on_max,
                "Vce_on_max": on.vce_on_max,
                "开通电流": on.turn_on_current,
                "dv/dt": on.dvdt,
                "di/dt": on.didt,
                "Ls_on": on.ls_on,
                "Ton": on.ton,
                "Td_on": on.td_on,
                "Tr": on.tr,
                "Pmax": on.pmax,
                "Eon": on.eon,
            }
            if name == "串扰电压":
                return f"{on.crosstalk_vmax:.6f}/{on.crosstalk_vmin:.6f}"
            return m.get(name)
        if section == "反向恢复":
            m = {
                "Irr": rr.irr,
                "Trr": rr.trr,
                "Vrr": rr.vrr,
                "dv/dt": rr.dvdt_max,
                "di/dt": rr.didt_irr,
                "Pdmax": rr.pdmax,
                "Err": rr.err,
            }
            return m.get(name)
        return None

    def _show_stored_metric_status(self, section: str, name: str) -> None:
        """点击参数仅放大波形，状态栏提示当前 extract 值。"""
        stored = self._stored_param_value(section, name)
        if stored is None:
            return
        if isinstance(stored, str):
            disp = stored
        else:
            from dpt_extractor.gui.result_table import format_metric_display

            disp = format_metric_display(section, name, float(stored))
        action_hint = (
            "拖动 Ha/Hb 后 A/B 自动跟随重算"
            if name in {"dv/dt", "di/dt"}
            else "拖动光标后重算"
        )
        self.statusBar().showMessage(
            f"{section}-{name}: 当前值={disp}（{action_hint}）"
        )

    def _peak_y_for_param(
        self, section: str, name: str, i0: int, i1: int
    ) -> float | None:
        if self.bundle is None:
            return None
        if self._metric_unavailable(section, name):
            return None
        from dpt_extractor.models.waveform import (
            bundle_reverse_recovery_current,
            bundle_total_current,
        )

        vce = self.bundle.get(self.profile.vce)
        ic = bundle_total_current(self.bundle, self.profile)
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        v_diode = self.bundle.maybe_get(self.profile.v_diode)

        if section == "短路过程":
            if name in {"短路电流Imax", "短路时间Tsc"}:
                seg = np.asarray(ic[i0 : i1 + 1], dtype=np.float64)
                if len(seg) == 0:
                    return 0.0
                return float(np.nanmax(seg))
            if name in {"短路能量Esc_本管", "短路能量Esc_对管"}:
                return None
            if name == "应力Vpeak_本管":
                return float(np.max(vce[i0 : i1 + 1]))
            if name == "应力Vpeak_对管":
                if v_diode is None:
                    return None
                return float(np.max(v_diode[i0 : i1 + 1]))
            if name == "Desat动作时间":
                threshold_v = getattr(self.cfg, "short_circuit_desat_threshold_v", None)
                if threshold_v is not None:
                    return float(threshold_v)

        if section == "关断过程":
            if name == "Ic_off_max":
                seg = np.asarray(ic[i0 : i1 + 1], dtype=np.float64)
                if len(seg) == 0:
                    return 0.0
                return float(seg[int(np.argmax(np.abs(seg)))])
            if name == "Vce_off_max":
                return float(np.max(vce[i0 : i1 + 1]))
        if section == "开通":
            if name == "Ic_on_max":
                seg = np.asarray(ic[i0 : i1 + 1], dtype=np.float64)
                if len(seg) == 0:
                    return 0.0
                return float(seg[int(np.argmax(np.abs(seg)))])
            if name == "Vce_on_max":
                return float(np.max(vce[i0 : i1 + 1]))
        if section == "反向恢复":
            if name == "Irr":
                return self._irr_peak_interactive(irr, i0, i1)
            if name == "Vrr":
                if v_diode is None:
                    return None
                return float(np.max(v_diode[i0 : i1 + 1]))
        return None

    def _secondary_y_for_param(
        self, section: str, name: str, i0: int, i1: int
    ) -> float | None:
        """Return the declared stable reference shown by the secondary line."""
        if self.bundle is None:
            return None
        if self._metric_unavailable(section, name):
            return None
        from dpt_extractor.models.waveform import (
            bundle_reverse_recovery_current,
            bundle_total_current,
        )

        vce = self.bundle.get(self.profile.vce)
        ic = bundle_total_current(self.bundle, self.profile)
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        v_diode = self.bundle.maybe_get(self.profile.v_diode)

        if section == "短路过程":
            if name in {"短路电流Imax", "短路时间Tsc"}:
                seg = np.asarray(ic[i0 : i1 + 1], dtype=np.float64)
                if len(seg) == 0:
                    return None
                return float(np.nanmin(seg))
            if name == "应力Vpeak_本管":
                return float(np.nanmin(vce[i0 : i1 + 1]))
            if name == "应力Vpeak_对管":
                if v_diode is None:
                    return None
                return float(np.nanmin(v_diode[i0 : i1 + 1]))

        if (section, name) in {
            ("关断过程", "Ic_off_max"),
            ("关断过程", "Vce_off_max"),
            ("开通", "Ic_on_max"),
            ("开通", "Vce_on_max"),
            ("反向恢复", "Vrr"),
        }:
            return self._default_extreme_reference(section, name)
        if section == "反向恢复":
            if name == "Irr":
                seg = np.asarray(irr[i0 : i1 + 1], dtype=np.float64)
                if len(seg) == 0:
                    return None
                return float(np.nanmin(seg))
        return None

    def _metric_value_from_extreme_line(
        self, section: str, name: str, line_value: float
    ) -> float:
        _ = section
        if name in {"Ic_off_max", "Ic_on_max", "短路电流Imax"}:
            return abs(float(line_value))
        return float(line_value)

    def _store_extreme_metric_value(
        self, section: str, name: str, metric_value: float
    ) -> None:
        if self.result is None:
            return
        value = float(metric_value)
        if section == "关断过程":
            if name == "Ic_off_max":
                self.result.turn_off.ic_off_max = value
            elif name == "Vce_off_max":
                self.result.turn_off.vce_off_max = value
            else:
                return
            self.result_table.set_metric_value(section, name, value)
            return
        if section == "开通":
            if name == "Ic_on_max":
                self.result.turn_on.ic_on_max = value
            elif name == "Vce_on_max":
                self.result.turn_on.vce_on_max = value
            else:
                return
            self.result_table.set_metric_value(section, name, value)
            return
        if section == "反向恢复" and name == "Vrr":
            self.result.reverse_recovery.vrr = value
            self.result_table.set_metric_value(section, name, value)
            return
        if section == "短路过程":
            sc = self.result.short_circuit
            if name == "短路电流Imax":
                sc.ic_max = value
                self.result.idc = value
                self.result.idc_set = value
            elif name == "应力Vpeak_本管":
                sc.vpeak_dut = value
            elif name == "应力Vpeak_对管":
                sc.vpeak_other = value
            else:
                return
            self.result_table.set_metric_value(section, name, value)

    def _set_extreme_horizontal_lines(
        self,
        section: str,
        name: str,
        i0: int,
        i1: int,
        t0_us: float,
        t1_us: float,
        *,
        primary_override: float | None = None,
        secondary_override: float | None = None,
    ) -> None:
        channel = self._channel_for_param(section, name)
        if not channel:
            return
        primary = (
            float(primary_override)
            if primary_override is not None
            else self._peak_y_for_param(section, name, i0, i1)
        )
        if primary is None:
            return
        use_window_marker = primary_override is None
        self.wave_plot.set_interval_peak_horizontal(
            float(primary),
            channel=channel,
            t0_us=t0_us if use_window_marker else None,
            t1_us=t1_us if use_window_marker else None,
            use_abs_peak=name in {"Ic_off_max", "Ic_on_max"},
        )
        secondary = (
            float(secondary_override)
            if secondary_override is not None
            else self._secondary_y_for_param(section, name, i0, i1)
        )
        if secondary is not None:
            self.wave_plot.set_interval_base_horizontal(
                float(secondary), channel=channel
            )

    def _irr_peak_interactive(self, irr: np.ndarray, i0: int, i1: int) -> float:
        idx = self._irr_peak_index_interactive(irr, i0, i1)
        if idx is None:
            return 0.0
        return abs(float(np.asarray(irr, dtype=np.float64)[idx]))

    def _irr_peak_index_interactive(
        self, irr: np.ndarray, i0: int, i1: int
    ) -> int | None:
        arr = np.asarray(irr, dtype=np.float64)
        if len(arr) == 0:
            return None
        i0 = max(0, min(int(i0), len(arr) - 1))
        i1 = max(i0, min(int(i1), len(arr) - 1))
        if self.result is not None and self.result.segments is not None:
            from dpt_extractor.metrics.irr_measure import irr_parameter_peak_index

            segs = self.result.segments
            idx = int(
                irr_parameter_peak_index(
                    arr,
                    segs.reverse_recovery[0],
                    segs.reverse_recovery[1],
                    segs.pulse2_on,
                    segs.turn_on[0],
                    segs.turn_on[1],
                )
            )
            if i0 <= idx <= i1:
                return idx

        seg = arr[i0 : i1 + 1]
        if len(seg) == 0:
            return None
        pos_i = int(np.nanargmax(seg))
        neg_i = int(np.nanargmin(seg))
        peak_pos = float(seg[pos_i])
        peak_neg = abs(float(seg[neg_i]))
        amp = max(peak_pos, peak_neg, 1.0)
        if peak_pos >= 0.1 * amp:
            return i0 + pos_i
        if peak_neg >= 0.1 * amp:
            return i0 + neg_i
        return i0 + pos_i

    def _sync_ls_off(self, crossing: DidtCrossingResult | None = None) -> None:
        """Refresh Ls_off from one voltage/current-coincident integration window."""
        if self.result is None:
            return
        key = ("关断过程", "Ls_off")
        manual = (
            self._manual_intervals.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if manual is not None:
            context = self._commutation_inductance_context(
                "关断过程",
                float(manual[0]) * 1e-6,
                float(manual[1]) * 1e-6,
                exact_off_interval=True,
            )
        elif (
            crossing is not None
            and crossing.t_pct_a_s is not None
            and crossing.t_pct_b_s is not None
        ):
            context = self._commutation_inductance_context(
                "关断过程",
                crossing.t_pct_a_s,
                crossing.t_pct_b_s,
            )
        elif crossing is not None:
            context = None
        else:
            context = self._commutation_inductance_context("关断过程")
        off = self.result.turn_off
        unavailable = context is None
        off.ls_off = float(context.value_nh) if context is not None else 0.0
        if unavailable:
            self.result.unavailable_metrics.add(key)
        else:
            self.result.unavailable_metrics.discard(key)
        self.result_table.set_metric_unavailable(*key, unavailable)
        self.result_table.set_metric_value(*key, None if unavailable else off.ls_off)

    def _sync_ls_on(self, crossing: DidtCrossingResult | None = None) -> None:
        """Refresh Ls_on from one voltage/current-coincident integration window."""
        if self.result is None:
            return
        key = ("开通", "Ls_on")
        manual = (
            self._manual_intervals.get(key)
            if self._manual_cursors_apply_to_current_waveform()
            else None
        )
        if manual is not None:
            context = self._commutation_inductance_context(
                "开通",
                float(manual[0]) * 1e-6,
                float(manual[1]) * 1e-6,
            )
        elif (
            crossing is not None
            and crossing.t_pct_a_s is not None
            and crossing.t_pct_b_s is not None
        ):
            context = self._commutation_inductance_context(
                "开通",
                crossing.t_pct_a_s,
                crossing.t_pct_b_s,
            )
        elif crossing is not None:
            context = None
        else:
            context = self._commutation_inductance_context("开通")
        on = self.result.turn_on
        unavailable = context is None
        on.ls_on = float(context.value_nh) if context is not None else 0.0
        if unavailable:
            self.result.unavailable_metrics.add(key)
        else:
            self.result.unavailable_metrics.discard(key)
        self.result_table.set_metric_unavailable(*key, unavailable)
        self.result_table.set_metric_value(*key, None if unavailable else on.ls_on)

    def _sync_off_time_relations(self, changed: str) -> None:
        """Keep Toff = Td_off + Tf during interactive edits."""
        if self.result is None:
            return
        off = self.result.turn_off
        if changed == "toff":
            # 保持当前 Td_off，占比缩放 Tf；若二者都近零则平分
            s = off.td_off + off.tf
            if s > 1e-9:
                ratio = max(0.0, min(1.0, off.td_off / s))
                off.td_off = off.toff * ratio
                off.tf = max(0.0, off.toff - off.td_off)
            else:
                off.td_off = off.toff * 0.5
                off.tf = off.toff * 0.5
        elif changed == "td_off":
            off.toff = max(0.0, off.td_off + off.tf)
        elif changed == "tf":
            off.toff = max(0.0, off.td_off + off.tf)
        self.result_table.set_metric_value("关断过程", "Toff", off.toff)
        self.result_table.set_metric_value("关断过程", "Td_off", off.td_off)
        self.result_table.set_metric_value("关断过程", "Tf", off.tf)

    def _sync_on_time_relations(self, changed: str) -> None:
        """Keep Ton = Td_on + Tr during interactive edits."""
        if self.result is None:
            return
        on = self.result.turn_on
        if changed == "ton":
            # 保持当前 Td_on，占比缩放 Tr；若二者都近零则平分
            s = on.td_on + on.tr
            if s > 1e-9:
                ratio = max(0.0, min(1.0, on.td_on / s))
                on.td_on = on.ton * ratio
                on.tr = max(0.0, on.ton - on.td_on)
            else:
                on.td_on = on.ton * 0.5
                on.tr = on.ton * 0.5
        elif changed == "td_on":
            on.ton = max(0.0, on.td_on + on.tr)
        elif changed == "tr":
            on.ton = max(0.0, on.td_on + on.tr)
        self.result_table.set_metric_value("开通", "Ton", on.ton)
        self.result_table.set_metric_value("开通", "Td_on", on.td_on)
        self.result_table.set_metric_value("开通", "Tr", on.tr)

    _IEC_TIMING_PARAMS = frozenset(
        {
            ("关断过程", "Toff"),
            ("关断过程", "Td_off"),
            ("关断过程", "Tf"),
            ("开通", "Ton"),
            ("开通", "Td_on"),
            ("开通", "Tr"),
        }
    )

    def _turn_on_timing_instants(self):
        from dpt_extractor.models.waveform import bundle_total_current

        assert self.bundle is not None and self.result is not None
        segs = self.result.segments
        assert segs is not None
        vge = self.bundle.get(self.profile.vge)
        ic = bundle_total_current(self.bundle, self.profile)
        on0, on1 = segs.turn_on
        return turn_on_timing_instants(
            self.bundle.t,
            vge,
            ic,
            on0,
            on1,
            segs.pulse2_on,
            self.bundle.dt,
            self.cfg,
            pulse2_off=segs.pulse2_off,
        )

    def _turn_off_timing_instants(self):
        from dpt_extractor.models.waveform import bundle_total_current

        assert self.bundle is not None and self.result is not None
        segs = self.result.segments
        assert segs is not None
        vge = self.bundle.get(self.profile.vge)
        ic = bundle_total_current(self.bundle, self.profile)
        off0, off1 = segs.turn_off
        return turn_off_timing_instants(
            self.bundle.t,
            vge,
            ic,
            off0,
            off1,
            segs.pulse1_off,
            self.bundle.dt,
            self.cfg,
            pulse1_on=segs.pulse1_on,
            pulse2_on=segs.pulse2_on,
        )

    def _iec_timing_interval_us(self, section: str, name: str) -> tuple[float, float] | None:
        """按 IEC60747-9 / ZF 阈值穿越定位 A/B 光标。"""
        if section == "开通":
            inst = self._turn_on_timing_instants()
            if name == "Ton":
                if inst.t_v10_s is None or inst.t_i90_s is None:
                    return None
                return inst.t_v10_s * 1e6, inst.t_i90_s * 1e6
            if name == "Td_on":
                if inst.t_v10_s is None or inst.t_i10_s is None:
                    return None
                return inst.t_v10_s * 1e6, inst.t_i10_s * 1e6
            if name == "Tr":
                if inst.t_i10_s is None or inst.t_i90_s is None:
                    return None
                return inst.t_i10_s * 1e6, inst.t_i90_s * 1e6
        if section == "关断过程":
            inst = self._turn_off_timing_instants()
            if name == "Toff":
                if inst.t_v90_s is None or inst.t_i10_s is None:
                    return None
                return inst.t_v90_s * 1e6, inst.t_i10_s * 1e6
            if name == "Td_off":
                if inst.t_v90_s is None or inst.t_i90_s is None:
                    return None
                return inst.t_v90_s * 1e6, inst.t_i90_s * 1e6
            if name == "Tf":
                if inst.t_i90_s is None or inst.t_i10_s is None:
                    return None
                return inst.t_i90_s * 1e6, inst.t_i10_s * 1e6
        return None

    def _refresh_iec_timing_status(
        self, section: str, name: str, t0_us: float, t1_us: float
    ) -> None:
        """进入 IEC 时间参数交互：仅摆放 A/B 与状态栏，不重算、不联动其它项。"""
        if self.result is None:
            return
        hint = self._iec_timing_status_hint(section, name)
        spec = f", {hint}" if hint else ""
        if section == "关断过程":
            off = self.result.turn_off
            val = {"Toff": off.toff, "Td_off": off.td_off, "Tf": off.tf}.get(name)
        elif section == "开通":
            on = self.result.turn_on
            val = {"Ton": on.ton, "Td_on": on.td_on, "Tr": on.tr}.get(name)
        else:
            val = None
        if val is None:
            return
        self.statusBar().showMessage(
            f"{section}-{name} 交互窗口: {t0_us:.3f}us ~ {t1_us:.3f}us{spec}, "
            f"实时值={val:.3f}"
        )

    def _iec_timing_status_hint(self, section: str, name: str) -> str:
        hints = {
            ("开通", "Ton"): "10%Vge→90%Icm",
            ("开通", "Td_on"): "10%Vge→10%Icm",
            ("开通", "Tr"): "10%Icm→90%Icm",
            ("关断过程", "Toff"): "90%Vge↓→10%Ic↓",
            ("关断过程", "Td_off"): "90%Vge↓→90%Ic↓",
            ("关断过程", "Tf"): "90%Ic↓→10%Ic↓",
        }
        return hints.get((section, name), "")

    def _default_trr_interval_us(self) -> tuple[float, float] | None:
        """
        Trr 默认 A/B 使用同一套核心 marker，避免默认光标与表格值分叉。
        """
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current
        from dpt_extractor.metrics.irr_measure import default_irr_trr_measure

        t = self.bundle.t
        segs = self.result.segments
        rr0, rr1 = segs.reverse_recovery
        on0, on1 = segs.turn_on
        irr = bundle_reverse_recovery_current(self.bundle, self.profile)
        marker = default_irr_trr_measure(
            t,
            irr,
            rr0,
            rr1,
            segs.pulse2_on,
            on0,
            on1,
            pulse2_off=segs.pulse2_off,
        )
        if marker is None:
            return None
        return float(marker.ta_s * 1e6), float(marker.tb_s * 1e6)

    def _turn_on_ic_max_numeric_window_indices(self) -> tuple[int, int] | None:
        """Unchanged numeric window used by extract._turn_on_ic_max_in_base_window."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        dt = max(float(self.bundle.dt), 1e-15)
        segs = self.result.segments
        ic = bundle_total_current(self.bundle, self.profile)
        vce = self.bundle.get(self.profile.vce)
        n = len(ic)
        if n == 0:
            return None
        on0, on1 = segs.turn_on
        s0 = max(0, min(on0, n - 2))
        s1 = max(s0 + 2, min(on1, n - 1))
        ic_top = turn_on_ic_top(ic, segs.pulse2_on, segs.pulse2_off, dt)
        vce_top = turn_on_vce_top_from_ic_rise(
            ic, vce, segs.pulse2_on, segs.pulse2_off, dt
        )
        abs_ic = np.abs(ic)
        pre0 = max(0, s0 - int(300e-9 / dt))
        pre1 = max(pre0 + 5, s0)
        ic_base = float(np.percentile(abs_ic[pre0:pre1], 50)) if pre1 > pre0 else 0.0
        ic_rise_th = ic_base + max(0.02 * max(ic_top, 1.0), 3.0)

        i_start = s0
        for k in range(s0, s1):
            if abs_ic[k] >= ic_rise_th:
                i_start = k
                break

        post0 = min(n - 1, max(i_start + int(120e-9 / dt), s0))
        post1 = max(post0 + 10, min(s1, post0 + int(700e-9 / dt)))
        if post1 <= post0 + 5:
            post0 = max(s0, s1 - int(500e-9 / dt))
            post1 = s1
        vce_base = (
            float(np.percentile(vce[post0:post1], 20))
            if post1 > post0
            else float(np.min(vce[s0:s1]))
        )
        vce_base_th = vce_base + max(0.02 * max(vce_top, 1.0), 2.0)

        i_end = s1
        for k in range(i_start, s1):
            if vce[k] <= vce_base_th:
                i_end = k
                break
        if i_end <= i_start + 2:
            i_end = s1
        return int(i_start), int(i_end)

    def _short_circuit_ic_default_cursors(
        self,
    ) -> tuple[float, float, float, float] | None:
        """Default short-circuit current cursors at the Ic-Hb crossings."""
        cursors = self._short_circuit_ic_default_context()
        if cursors is not None:
            return (
                cursors.t_a_s * 1e6,
                cursors.t_b_s * 1e6,
                cursors.hb_a,
                cursors.ha_a,
            )
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = self.bundle.t
        if len(t) == 0:
            return None
        gate0, gate1 = self.result.segments.turn_off
        i0 = max(0, min(int(gate0), len(t) - 1))
        i1 = max(i0, min(int(gate1), len(t) - 1))
        return t[i0] * 1e6, t[i1] * 1e6, 0.0, 0.0

    def _short_circuit_ic_default_context(
        self,
    ) -> ShortCircuitCurrentCursors | None:
        """Return only a valid short-current Base-crossing context."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        t = self.bundle.t
        if len(t) == 0:
            return None
        ic = np.asarray(bundle_total_current(self.bundle, self.profile), dtype=np.float64)
        gate0, gate1 = self.result.segments.turn_off
        cursors = short_circuit_current_cursors(
            t,
            ic,
            gate0,
            gate1,
            self.bundle.dt,
            smooth_ns=self.cfg.smoothing.detect_window_ns,
        )
        if cursors is None and len(t) > 1:
            cursors = short_circuit_current_cursors(
                t,
                ic,
                0,
                len(t) - 1,
                self.bundle.dt,
                smooth_ns=self.cfg.smoothing.detect_window_ns,
            )
        return cursors

    def _short_circuit_tsc_cursors(
        self,
    ) -> tuple[float, float, float, float] | None:
        """Short-circuit Tsc cursors using the selected Tsc range only."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        start_pct, end_pct, normalized = short_circuit_tsc_range_percentages(
            self.cfg.short_circuit_tsc_range
        )
        if normalized == SHORT_CIRCUIT_TSC_RANGE_DEFAULT:
            return self._short_circuit_ic_default_cursors()
        if abs(start_pct - end_pct) > 1e-12:
            return self._short_circuit_ic_default_cursors()
        from dpt_extractor.models.waveform import bundle_total_current

        t = self.bundle.t
        if len(t) == 0:
            return None
        ic = np.asarray(bundle_total_current(self.bundle, self.profile), dtype=np.float64)
        gate0, gate1 = self.result.segments.turn_off
        cursors = short_circuit_current_percent_cursors(
            t,
            ic,
            gate0,
            gate1,
            self.bundle.dt,
            smooth_ns=self.cfg.smoothing.detect_window_ns,
            percent=start_pct,
        )
        if cursors is None and len(t) > 1:
            cursors = short_circuit_current_percent_cursors(
                t,
                ic,
                0,
                len(t) - 1,
                self.bundle.dt,
                smooth_ns=self.cfg.smoothing.detect_window_ns,
                percent=start_pct,
            )
        if cursors is None:
            return self._short_circuit_ic_default_cursors()
        return (
            cursors.t_a_s * 1e6,
            cursors.t_b_s * 1e6,
            cursors.hb_a,
            cursors.ha_a,
        )

    def _short_circuit_vpeak_default_cursors(
        self,
        voltage_channel: str,
        gate_channel: str | None = None,
    ) -> tuple[float, float, float, float] | None:
        """Default Vpeak cursors using Vge, or valid current A/B as fallback."""
        cursors = self._short_circuit_vpeak_default_context(
            voltage_channel,
            gate_channel=gate_channel,
        )
        if cursors is None:
            return None
        return (
            cursors.t_a_s * 1e6,
            cursors.t_b_s * 1e6,
            cursors.hb_a,
            cursors.ha_a,
        )

    def _short_circuit_vpeak_default_context(
        self,
        voltage_channel: str,
        gate_channel: str | None = None,
    ) -> ShortCircuitCurrentCursors | None:
        """Return Vpeak values together with the active A/B boundary source."""
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = self.bundle.t
        if len(t) == 0:
            return None
        gate_ref = gate_channel or self.profile.vge
        if not gate_ref or not self.bundle.has_channel_reference(gate_ref):
            return None
        if not voltage_channel or not self.bundle.has_channel_reference(voltage_channel):
            return None
        vge = np.asarray(self.bundle.get(gate_ref), dtype=np.float64)
        voltage = np.asarray(self.bundle.get(voltage_channel), dtype=np.float64)
        gate0, gate1 = self.result.segments.turn_off
        cursors = short_circuit_vpeak_cursors(
            t,
            vge,
            voltage,
            gate0,
            gate1,
            self.bundle.dt,
            smooth_ns=self.cfg.smoothing.detect_window_ns,
            current_cursors=self._short_circuit_ic_default_context(),
        )
        return cursors

    def _short_circuit_desat_channel(self) -> str | None:
        if self.bundle is None:
            return None
        return find_desat_voltage_channel(self.bundle, getattr(self.profile, "vdesat", ""))

    def _short_circuit_desat_default_cursors(
        self,
    ) -> tuple[float, float, float, float] | None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        desat_channel = self._short_circuit_desat_channel()
        threshold_v = getattr(self.cfg, "short_circuit_desat_threshold_v", None)
        if desat_channel is None or threshold_v is None:
            return None
        t = self.bundle.t
        if len(t) == 0:
            return None
        gate0, gate1 = self.result.segments.turn_off
        cursors = short_circuit_desat_cursors(
            t,
            np.asarray(self.bundle.get(self.profile.vge), dtype=np.float64),
            np.asarray(self.bundle.get(desat_channel), dtype=np.float64),
            gate0,
            gate1,
            self.bundle.dt,
            threshold_v=float(threshold_v),
            smooth_ns=self.cfg.smoothing.detect_window_ns,
        )
        if cursors is None:
            return None
        return (
            cursors.t_a_s * 1e6,
            cursors.t_b_s * 1e6,
            cursors.hb_a,
            cursors.ha_a,
        )

    def _short_circuit_energy_peak_marker(
        self,
        name: str,
        i0: int,
        i1: int,
    ) -> tuple[float, str] | None:
        """Return a displayable Ha marker for short-circuit Esc, if a real trace exists."""
        if self.bundle is None or self.result is None:
            return None
        sc = self.result.short_circuit
        other = name == "短路能量Esc_对管"
        math_channel = sc.energy_other_channel if other else sc.energy_dut_channel
        peak, source = short_circuit_energy_peak_value(
            self.bundle,
            self.profile,
            i0,
            i1,
            other=other,
            math_channel=math_channel or None,
        )
        if source and self.bundle.has_channel_reference(source):
            return float(peak), source
        return None

    def _short_circuit_ic_window_indices(self) -> tuple[int, int] | None:
        cursors = self._short_circuit_ic_default_cursors()
        if cursors is None or self.bundle is None:
            return None
        t_a_us, t_b_us, _hb, _ha = cursors
        t = self.bundle.t
        if len(t) == 0:
            return None
        i0 = int(np.searchsorted(t, min(t_a_us, t_b_us) * 1e-6, side="left"))
        i1 = int(np.searchsorted(t, max(t_a_us, t_b_us) * 1e-6, side="left"))
        i0 = max(0, min(i0, len(t) - 1))
        i1 = max(i0, min(i1, len(t) - 1))
        return i0, i1

    def _turn_off_ic_off_max_cursor_current(self) -> np.ndarray | None:
        """Return Ic in the same signed coordinate system as the visible cursor trace."""

        if self.bundle is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        direct = self.bundle.maybe_get(self.profile.ic)
        if direct is not None:
            return np.asarray(direct, dtype=np.float64)
        try:
            return np.asarray(
                bundle_total_current(self.bundle, self.profile), dtype=np.float64
            )
        except KeyError:
            return None

    def _turn_off_ic_off_max_cursor_context(
        self,
    ) -> tuple[int, int, float] | None:
        """Default Ic_off_max display interval and signed current Base level.

        A/B is the peak-centred display interval (peak +/- 300 ns, clipped to
        the turn-off window); the signed Base level stays the extraction-owned
        Hb reference.
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        segs = self.result.segments
        t = self.bundle.t
        if len(t) < 2:
            return None
        cache_key = (
            "turn_off_ic_off_max",
            id(self.bundle),
            id(self.result),
            self.profile.code,
        )
        cached = self._default_cursor_context_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
        dt = max(float(self.bundle.dt), 1e-15)
        vce = self.bundle.get(self.profile.vce)
        ic = self._turn_off_ic_off_max_cursor_current()
        if ic is None:
            return None
        fall_window = self._turn_off_ic_off_max_fall_window_indices()
        fall_start, fall_end = (
            fall_window if fall_window is not None else segs.turn_off
        )
        didt_context = self.result.didt_contexts.get(("关断过程", "di/dt"))
        vce_context = self._turn_off_vce_stable_cursor_context()
        if (
            isinstance(didt_context, DidtMeasurementContext)
            and didt_context.base_window is not None
            and vce_context is not None
        ):
            from dpt_extractor.metrics.plateau_level import (
                _plateau_mid_without_isolated_spikes,
                turn_off_ic_off_max_display_span_indices,
            )

            n = min(len(t), len(vce), len(ic))
            peak_point = self._turn_off_ic_off_max_default_peak_point()
            peak_idx = (
                int(peak_point[0])
                if peak_point is not None
                else max(0, min(int(fall_start), n - 2))
            )
            b0, b1 = (int(value) for value in didt_context.base_window)
            b0 = max(0, min(b0, n - 1))
            b1 = max(b0, min(b1, n - 1))
            block = np.asarray(ic[b0 : b1 + 1], dtype=np.float64)
            if len(block):
                signed_base = float(_plateau_mid_without_isolated_spikes(block))
                # 2026-11-18 用户拍板：Ic_off_max 的默认 A/B 改为以权威峰值
                # （Vge 关断电流下降窗内 argmax(|Ic|)，与 ic_off_max 同一窗）为
                # 中心、左右各 300ns 的显示取值区间，夹到本次关断窗内并保证
                # A < B。数值仍是区间内 |Ic| 最大值；峰值必在区间内，故
                # Ic_off_max 数值不变，Ha=既有峰值、Hb=既有 Base 稳定值也不变。
                display = turn_off_ic_off_max_display_span_indices(
                    int(peak_idx),
                    max(0, min(int(segs.turn_off[0]), n - 1)),
                    max(0, min(int(segs.turn_off[1]), n - 1)),
                    dt,
                )
                if display is not None:
                    context = (
                        int(display[0]),
                        int(display[1]),
                        float(signed_base),
                    )
                    self._default_cursor_context_cache[cache_key] = context
                    return context
                # 退化（Ic 全零或关断窗过窄）时退回历史「甲 · 稳定抬升前
                # Base」落点：A 取 Vce 抬升前 Base 稳定段代表点，B 取
                # didt_context.base_window 内最接近 Base 电平的代表点。
                a_idx = max(0, min(int(vce_context[0]), n - 2))
                if a_idx >= peak_idx and peak_idx > 0:
                    base_target = float(vce[a_idx])
                    pre_hi = max(0, peak_idx - 1)
                    pre_lo = max(
                        int(segs.turn_off[0]),
                        pre_hi - max(8, int(round(500e-9 / dt))),
                    )
                    candidates = np.arange(pre_lo, pre_hi + 1, dtype=np.int64)
                    if len(candidates):
                        a_idx = int(
                            candidates[
                                int(np.argmin(np.abs(vce[candidates] - base_target)))
                            ]
                        )
                # 回退路径沿 2026-10-16 拍板「② 关断 B 落点 = 甲 · 稳定抬升前 Base」：
                # `Ic_off_max` 的 B 回到 `didt_context.base_window`（Vce/Ic 主抬升前
                # 的稳定 Base 窗）内最接近该 Base 电平的代表点，等同干净 HEAD 行为，
                # 与 accepted `turn-off-delta-vce-stable-range-cursors-v24` 一致。
                # 本批未提交改动曾优先取 Ic 主下降后（`first_post_edge_stable_band_center_index`）
                # 的首个稳定带中心作为 B；该落点与拍板不符，已按拍板移除。
                # Ha/Hb 仍绑定既有最大值与 Base 稳定值，不因 B 落点改变。
                candidates = np.arange(b0, b1 + 1, dtype=np.int64)
                valid = candidates[candidates > max(a_idx, peak_idx)]
                if len(valid) == 0:
                    valid = candidates
                center = 0.5 * (b0 + b1)
                radius = max(1.0, 0.5 * (b1 - b0 + 1))
                level_error = np.abs(ic[valid] - signed_base)
                time_penalty = (
                    1e-6
                    * max(abs(signed_base), 1.0)
                    * np.abs(valid.astype(np.float64) - center)
                    / radius
                )
                b_idx = int(valid[int(np.argmin(level_error + time_penalty))])
                b_idx = max(a_idx + 1, min(b_idx, n - 1))
                context = (int(a_idx), int(b_idx), float(signed_base))
                self._default_cursor_context_cache[cache_key] = context
                return context

        next_pulse_on = (
            None if self.result.single_pulse_mode else int(segs.pulse2_on)
        )
        context = turn_off_ic_off_max_cursor_context(
            t,
            vce,
            ic,
            segs.turn_off[0],
            segs.turn_off[1],
            segs.pulse1_on,
            segs.pulse1_off,
            fall_start,
            fall_end,
            dt,
            next_pulse_on=next_pulse_on,
        )
        self._default_cursor_context_cache[cache_key] = context
        return context

    def _turn_off_ic_off_max_fall_window_indices(
        self,
    ) -> tuple[int, int] | None:
        """Reuse the extraction-owned turn-off current search window.

        Parameter-card clicks must not rerun the full-record Vge edge search.
        The canonical di/dt context is built from the exact same fall window
        during extraction, so its stored search bounds are the fast default.
        The legacy calculation is retained only as a compatibility fallback
        for synthetic/older results that do not carry contexts.
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        context = self.result.didt_contexts.get(("关断过程", "di/dt"))
        if isinstance(context, DidtMeasurementContext) and context.search_window:
            return tuple(int(value) for value in context.search_window)
        segs = self.result.segments
        return turn_off_ic_fall_window(
            self.bundle.t,
            self.bundle.get(self.profile.vge),
            segs.turn_off[0],
            segs.turn_off[1],
            segs.pulse1_on,
            segs.pulse1_off,
            segs.pulse2_on,
            self.bundle.dt,
            self.cfg,
        )

    def _turn_off_vce_stable_cursor_context(
        self,
    ) -> tuple[int, int, float] | None:
        """Vce Base before turn-off rise through stable blocking Top."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = self.bundle.t
        if len(t) < 2:
            return None
        segs = self.result.segments
        off0, off1 = segs.turn_off
        off0 = max(0, min(int(off0), len(t) - 2))
        off1 = max(off0 + 1, min(int(off1), len(t) - 1))
        dt = max(float(self.bundle.dt), 1e-15)
        top_v = float(
            self.result.turn_off.vce_off_max - self.result.turn_off.delta_vce
        )
        vce = np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64)
        peak_idx = off0 + int(np.nanargmax(vce[off0 : off1 + 1]))
        blocking_end = off1
        if not self.result.single_pulse_mode and int(segs.pulse2_on) > peak_idx:
            blocking_end = max(
                off1,
                min(
                    len(t) - 1,
                    int(segs.pulse2_on) - max(1, int(200e-9 / dt)),
                ),
            )
        a_idx, b_idx = turn_off_delta_vce_cursor_range_indices(
            t,
            vce,
            off0,
            off1,
            dt,
            top_v,
            search_end=blocking_end,
        )
        return int(a_idx), int(b_idx), float(top_v)

    def _turn_off_vce_off_max_cursor_context(
        self,
    ) -> tuple[int, int, float] | None:
        """Vce_off_max default A/B = authoritative peak +/- 300 ns.

        The third value keeps the card's unchanged Hb reference (Vce Top
        level).  ``Delta Vce`` keeps using the stable-platform context, so its
        own default cursors are untouched.
        """

        stable = self._turn_off_vce_stable_cursor_context()
        peak = self._default_extreme_peak_point("关断过程", "Vce_off_max")
        if stable is None or peak is None:
            return None
        # 2026-11-18 (P2-1): 物理阶段包络 ∪ 峰值 ±300ns，禁止裸事件段裁剪。
        span = _stage_union_span_for_trace(
            self.bundle.t,
            self.bundle.dt,
            int(peak[0]),
            int(stable[0]),
            int(stable[1]),
            values=np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64),
            peak_value=float(peak[1]),
        )
        if span is None:
            return stable
        return int(span[0]), int(span[1]), float(stable[2])

    def _turn_on_vce_stable_cursor_context(
        self,
    ) -> tuple[int, int, float, float] | None:
        """Vce stable Top before turn-on fall through stable Base after it."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        t = self.bundle.t
        if len(t) < 2:
            return None
        segs = self.result.segments
        on0, on1 = segs.turn_on
        on0 = max(0, min(int(on0), len(t) - 2))
        on1 = max(on0 + 1, min(int(on1), len(t) - 1))
        context = self.result.dvdt_contexts.get(("开通", "dv/dt"))
        if not isinstance(context, DvdtMeasurementContext):
            context = self._turn_on_dvdt_context(
                float(t[on0] * 1e6), float(t[on1] * 1e6)
            )
        if context is None:
            return None
        base_v = float(context.base_v)
        top_v = float(context.top_v)
        event_end = min(len(t) - 1, max(on1, int(segs.pulse2_off) - 1))
        a_idx, b_idx = turn_on_vce_stable_cursor_range_indices(
            self.bundle.get(self.profile.vce),
            on0,
            on1,
            self.bundle.dt,
            base_v,
            top_v,
            search_end=event_end,
        )
        # Vce_on_max is still calculated by the historical Vge-to-Vce numeric
        # window.  If a small pre-fall ripple puts that unchanged maximum just
        # before the latest quiet Top sample, keep A on the same Top band but
        # move it left so the displayed physical range contains the result.
        vce = np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64)
        from dpt_extractor.models.waveform import bundle_total_current

        ic = bundle_total_current(self.bundle, self.profile)
        vge = self.bundle.get(self.profile.vge)
        numeric_top = turn_on_vce_top_from_ic_rise(
            ic, vce, segs.pulse2_on, segs.pulse2_off, self.bundle.dt
        )
        w0, w1 = turn_on_vce_on_max_window_indices(
            t,
            vge,
            vce,
            on0,
            on1,
            segs.pulse2_on,
            segs.pulse2_off,
            self.bundle.dt,
            numeric_top,
        )
        w0 = max(0, min(int(w0), len(vce) - 1))
        w1 = max(w0, min(int(w1), len(vce) - 1))
        peak_idx = w0 + int(np.nanargmax(vce[w0 : w1 + 1]))
        if a_idx > peak_idx:
            dt = max(float(self.bundle.dt), 1e-15)
            candidate_lo = max(on0, peak_idx - max(8, int(200e-9 / dt)))
            candidates = np.arange(candidate_lo, peak_idx + 1, dtype=np.int64)
            if len(candidates):
                a_idx = int(
                    candidates[int(np.argmin(np.abs(vce[candidates] - top_v)))]
                )
        return int(a_idx), int(b_idx), float(base_v), float(top_v)

    def _vge_turn_on_ten_percent_index(self) -> int | None:
        """Vge 开通起点：10% 幅度上升穿越的第一个原始采样索引。

        用户口径（#4）：Vce_on_max 的左光标不能越过 Vge 开通起点。这里只用
        本侧 Vge 通道自身的前/后电平定阈值（方向自适应，上/下桥通用），
        返回原始采样索引供显示区间做硬下界。
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        channel = getattr(self.profile, "vge", None)
        if not channel:
            return None
        try:
            vge = np.asarray(self.bundle.get(channel), dtype=float)
        except (KeyError, ValueError):
            return None
        t = np.asarray(self.bundle.t, dtype=float)
        n = len(t)
        if n < 64 or len(vge) != n:
            return None
        segs = self.result.segments
        seg_lo = max(0, min(int(segs.turn_on[0]), n - 1))
        seg_hi = max(seg_lo, min(int(segs.turn_on[1]), n - 1))
        dt = max(float(self.bundle.dt), 1e-15)
        pre_n = max(4, int(round(400e-9 / dt)))
        pre_lo = max(0, seg_lo - pre_n)
        pre_hi = max(pre_lo + 2, seg_lo - max(1, int(round(20e-9 / dt))))
        post_lo = min(seg_hi, seg_lo + max(1, int(round(150e-9 / dt))))
        post_hi = min(n - 1, post_lo + max(4, int(round(300e-9 / dt))))
        if pre_hi - pre_lo < 4 or post_hi - post_lo < 4:
            return None
        v_lo = float(np.percentile(vge[pre_lo:pre_hi], 5))
        v_hi = float(np.percentile(vge[post_lo:post_hi], 95))
        if abs(v_hi - v_lo) < 1.0:
            return None
        threshold = threshold_value(v_lo, v_hi, 0.10)
        search_lo = pre_lo
        search_hi = min(seg_hi, seg_lo + max(4, int(round(200e-9 / dt))))
        ts = t[search_lo : search_hi + 1]
        smoothed = smooth(vge[search_lo : search_hi + 1], dt, 15.0)
        tv = crossing_time(ts, smoothed, threshold, "rising", start=0)
        if tv is None or not np.isfinite(tv):
            return None
        idx = int(np.searchsorted(t, float(tv), side="left"))
        # 2026-11-19（Lead 复核）：插值穿越点在平滑后可能比实测 10% 穿越早几 ns。
        # 取「连续 >=2ns 已高于阈值」的首个原始采样：物理上保证 A 落在 Vge
        # 确实已经抬过 10% 的位置，而不是插值意义上“刚好碰上”。
        hold = max(1, int(round(2e-9 / dt)))
        start = max(search_lo, min(int(idx), search_hi))
        above = np.asarray(smoothed >= threshold, dtype=np.int64)
        offset = start - search_lo
        if 0 <= offset < above.size:
            prefix = np.concatenate(([0], np.cumsum(above)))
            tail = above[offset:]
            run_start = None
            acc = 0
            for k, flag in enumerate(tail):
                acc = acc + 1 if flag else 0
                if acc >= hold:
                    run_start = offset + k - hold + 1
                    break
            if run_start is None:
                hits = np.flatnonzero(
                    np.convolve(above, np.ones(hold, dtype=np.int64), mode="valid")
                    >= hold
                )
                if len(hits):
                    run_start = int(hits[0])
            if run_start is not None:
                idx = max(int(idx), search_lo + int(run_start))
        return max(0, min(idx, n - 1))

    def _turn_on_vce_settle_band_start_index(
        self,
        vce: np.ndarray,
        peak_idx: int,
        base_v: float,
        top_v: float,
        start_limit: int | None = None,
    ) -> int | None:
        """回落之后第一个 1.5µs 稳态带的起点索引（唯一化“第一个平稳点”）。

        用户口径（#4）：右光标不能停在回落曲线上，也不能太靠右——取回落后
        第一个真正稳态的平台带（1.5µs 内不再漂移）的起点，再往右一点点。
        只判“平”，不判“等于 Base”：低电压工况的平台可能高于 Base。
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        n = len(vce)
        dt = max(float(self.bundle.dt), 1e-15)
        segs = self.result.segments
        seg_lo = max(0, min(int(segs.turn_on[0]), n - 1))
        seg_hi = max(seg_lo, min(int(segs.turn_on[1]), n - 1))
        span = max(abs(float(top_v) - float(base_v)), 1.0)
        diffs = np.abs(np.diff(np.unique(np.asarray(vce, dtype=float))))
        lsb = float(np.median(diffs)) if diffs.size else 0.0
        tol = max(6.0 * lsb, 0.02 * span)
        if not np.isfinite(tol) or tol <= 0.0:
            return None
        # 主回落结束点：峰后首次连续 5ns 低于 base+50%span
        sustain = max(2, int(round(5e-9 / dt)))
        fall_hi = max(peak_idx + 1, seg_hi)
        below = np.asarray(vce[peak_idx : fall_hi + 1] <= float(base_v) + 0.5 * span)
        start_scan = peak_idx + 1
        if below.size >= sustain:
            prefix = np.concatenate(([0], np.cumsum(below.astype(np.int64))))
            hits = np.flatnonzero(
                prefix[sustain:] - prefix[:-sustain] >= sustain
            )
            if len(hits):
                start_scan = peak_idx + int(hits[0]) + 1
        band_n = max(16, int(round(1.5e-6 / dt)))
        step = max(1, int(round(10e-9 / dt)))
        # 稳态带允许越过事件段尾（由调用方把「事件段尾+200ns」护栏传进来夹取 B），
        # 否则 1.5us 窗口在 1us 级事件段内永远放不下，规则会退化成死代码。
        limit = int(seg_hi) if start_limit is None else int(start_limit)
        last_start = min(limit, n - band_n)
        for start in range(start_scan, last_start + 1, step):
            band = np.asarray(vce[start : start + band_n], dtype=float)
            if band.size != band_n or not np.all(np.isfinite(band)):
                continue
            p05, p95 = np.percentile(band, [5, 95])
            third = max(2, band_n // 3)
            if float(p95 - p05) > tol:
                continue
            if (
                abs(float(np.median(band[:third]) - np.median(band[-third:])))
                > 0.25 * tol
            ):
                continue
            return int(start)
        return None

    def _turn_on_vce_on_max_cursor_context(
        self,
    ) -> tuple[int, int, float, float] | None:
        """Bracket the extraction peak and the first settled Vce Base band.

        Only Vce_on_max owns these display times.  In particular, tightening
        A toward the peak must not move Delta Vce's Top cursor, redefine the
        numeric peak window, or recalculate either horizontal amplitude.
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        cache_key = (
            "turn_on_vce_on_max",
            id(self.bundle),
            id(self.result),
            self.profile.code,
        )
        cached = self._default_cursor_context_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
        context = self._turn_on_vce_stable_cursor_context()
        peak = self._default_extreme_peak_point("开通", "Vce_on_max")
        if context is None or peak is None:
            return None
        a_idx, b_idx, base_v, top_v = context
        peak_idx = int(peak[0])
        vce = np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64)
        n = len(vce)
        if n < 2 or peak_idx <= 0:
            return context
        dt = max(float(self.bundle.dt), 1e-15)
        segs = self.result.segments
        span = max(abs(top_v - base_v), 1.0)

        # 2026-11-19（用户 #4）：A 不再取“峰值邻域 Top 带细化点”，改为
        # A = clamp(峰值 - 300ns, Vge 开通起点(10% 幅度), 峰值)；见下方终段。

        # Locate the sustained Vce fall independently of a user-selected
        # slope percentage.  A pre-fall ripple can own the maximum long before
        # the main fall, so searching for Base from the peak alone is unsafe.
        search_end = min(
            n - 1, int(segs.pulse2_off) - max(3, int(round(50e-9 / dt)))
        )
        fall_hi = min(search_end, max(peak_idx + 1, int(segs.turn_on[1])))
        below = np.asarray(
            vce[peak_idx : fall_hi + 1] <= base_v + 0.5 * span, dtype=np.int64
        )
        sustain_n = max(2, int(round(5e-9 / dt)))
        if len(below) >= sustain_n:
            prefix = np.concatenate(([0], np.cumsum(below, dtype=np.int64)))
            hits = np.flatnonzero(
                prefix[sustain_n:] - prefix[:-sustain_n] >= sustain_n
            )
            if len(hits):
                edge_idx = peak_idx + int(hits[0])
                width = max(16, int(round(200e-9 / dt)))
                ref_lo = max(edge_idx, b_idx - width // 2)
                ref_hi = min(search_end + 1, ref_lo + width)
                reference = vce[ref_lo:ref_hi]
                noise = (
                    min(
                        float(
                            np.nanpercentile(reference, 95)
                            - np.nanpercentile(reference, 5)
                        ),
                        0.025 * span,
                    )
                    if len(reference)
                    else 0.0
                )
                # Low Vce can still be on the falling tail despite being only
                # a few percent of the bus voltage.  Use a tighter Base gate
                # for this card, without changing the shared Ic/Top matcher.
                first = edge_idx + max(2, int(round(30e-9 / dt)))
                last = search_end - width + 1
                step = max(1, width // 16)
                starts = list(range(first, last + 1, step))
                if starts and starts[-1] != last:
                    starts.append(last)
                for start in starts:
                    band = vce[start : start + width]
                    if not np.all(np.isfinite(band)):
                        continue
                    p05, p95 = np.percentile(band, [5, 95])
                    width_limit = max(1.35 * noise, 0.025 * span)
                    half = width // 2
                    if (
                        float(p95 - p05) <= width_limit
                        and float(np.std(band)) <= 0.5 * width_limit
                        and abs(float((p05 + p95) * 0.5) - base_v)
                        <= max(0.5 * noise, 0.01 * span)
                        and abs(
                            float(np.median(band[:half]) - np.median(band[half:]))
                        )
                        <= max(noise, 0.02 * span)
                    ):
                        b_idx = int(start + half)
                        break
        # 2026-11-19（用户 #4，替代 v3.0.16 的“峰值±300ns ∪ 阶段包络”）：
        # A = clamp(峰值 - 300ns, Vge 开通起点 10% 幅度, 峰值)；
        # B = 回落第一个 1.5µs 稳态带起点 + 20ns（唯一化“第一个平稳点”），
        #     硬护栏 B <= min(下一次关断起点, 事件段尾 + 200ns)；
        # 找不到稳态带时保留已细化 B（不改变量）并打内部降级标记。
        half_n = max(1, int(round(300e-9 / dt)))
        vge_start_idx = self._vge_turn_on_ten_percent_index()
        segment_lo = max(0, min(int(segs.turn_on[0]), n - 1))
        a_floor = segment_lo
        self._turn_on_vce_on_max_peak_precedes_vge = False
        if vge_start_idx is None:
            a_floor = segment_lo
        elif int(vge_start_idx) <= peak_idx:
            a_floor = max(segment_lo, int(vge_start_idx))
        else:
            # 峰值本身早于门极开通：两条要求在物理上互斥，取“峰值左移”一侧并标记。
            self._turn_on_vce_on_max_peak_precedes_vge = True
            a_floor = segment_lo
        guarded_floor = a_floor
        if vge_start_idx is not None and a_floor < peak_idx:
            guarded_floor = a_floor + max(1, int(round(5e-9 / dt)))
        if a_floor >= peak_idx or guarded_floor >= peak_idx:
            # Vge 开通起点（含余量）已到/越过 Vce 峰值："A 不越 Vge 起点"与
            # "峰值在区间内"物理互斥，退化为峰值左移并打内部降级标记。
            if vge_start_idx is not None:
                self._turn_on_vce_on_max_peak_precedes_vge = True
            a_idx = max(segment_lo, peak_idx - half_n)
        else:
            # 10% 穿越点按不同阈值基准会有 ±dt 级差异（红队A 口径 23.7982 vs
            # 本实现 23.7960）。floor 已含 5ns 量化余量，保证任何 10% 口径下
            # A 都在 Vge 已开通的一侧，不会落回“Vge 尚未开始”区间。
            a_idx = max(peak_idx - half_n, guarded_floor)
        a_idx = max(segment_lo, min(int(a_idx), peak_idx - 1))

        next_off_idx = int(segs.pulse2_off) if segs.pulse2_off is not None else n - 1
        next_off_idx = max(int(segs.turn_on[1]) + 1, min(next_off_idx, n - 1))
        b_cap = min(
            next_off_idx,
            int(segs.turn_on[1]) + max(1, int(round(200e-9 / dt))),
        )
        b_cap = max(b_cap, peak_idx + 1)
        settle_start = self._turn_on_vce_settle_band_start_index(
            vce, peak_idx, float(base_v), float(top_v), b_cap
        )
        self._turn_on_vce_on_max_settle_fallback = settle_start is None
        if settle_start is not None:
            b_idx = int(settle_start) + max(1, int(round(20e-9 / dt)))
            b_idx = min(b_idx, b_cap)
        b_idx = max(int(b_idx), peak_idx + 1)
        b_idx = min(int(b_idx), n - 1)
        if not (0 <= a_idx <= peak_idx < b_idx < n):
            return context
        context = (int(a_idx), int(b_idx), float(base_v), float(top_v))
        self._default_cursor_context_cache[cache_key] = context
        return context

    def _turn_on_vce_on_max_degrade_note(self, section: str, name: str) -> str:
        """把退化状态写进既有状态栏文案（不新增任何弹窗/提示）。

        两个降级标记的实际消费方：卡片状态栏在这两种工况下追加说明，避免
        “A 被夹到段首/峰值”或“B 保留细化值”被误读成规则失效。
        """

        if (section, name) != ("开通", "Vce_on_max"):
            return ""
        notes = []
        if getattr(self, "_turn_on_vce_on_max_peak_precedes_vge", False):
            notes.append("峰值早于Vge开通起点：A退化为峰值左移")
        if getattr(self, "_turn_on_vce_on_max_settle_fallback", False):
            notes.append("未找到1.5µs稳态带：B保留细化值")
        return "" if not notes else "；" + "；".join(notes)


    def _turn_on_ic_on_max_cursor_context(
        self,
    ) -> tuple[int, int, float] | None:
        """Ic Base before its rise through the first stable post-ringing Top.

        This is a display-only context.  The extraction-owned Ic maximum and
        the stored result are intentionally left untouched.  Both vertical
        endpoints belong to Ic so the interval visibly spans the current
        transition rather than ending on the unrelated Vce platform.
        """

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.metrics.plateau_level import (
            _plateau_mid_without_isolated_spikes,
        )

        cache_key = (
            "turn_on_ic_on_max",
            id(self.bundle),
            id(self.result),
            self.profile.code,
        )
        cached = self._default_cursor_context_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
        current = self._turn_off_ic_off_max_cursor_current()
        numeric_window = self._turn_on_ic_max_numeric_window_indices()
        if current is None or numeric_window is None:
            return None
        n = len(current)
        if n < 2:
            return None
        dt = max(float(self.bundle.dt), 1e-15)
        segs = self.result.segments
        peak_idx, _signed_peak = self._turn_on_ic_on_max_default_peak_point(
            numeric_window=numeric_window
        ) or (numeric_window[0], 0.0)
        # Preserve the existing horizontal Hb reference.  This request changes
        # only the vertical display times, not the max or either horizontal
        # amplitude.  A may use a closer Ic Base band without redefining Hb.
        reference_hi = max(0, int(numeric_window[0]) - max(1, int(30e-9 / dt)))
        reference_lo = max(0, reference_hi - max(8, int(200e-9 / dt)))
        signed_base = float(
            _plateau_mid_without_isolated_spikes(current[reference_lo : reference_hi + 1])
        )
        base_window, top_window = turn_on_current_hb_ha_window_indices(
            self.bundle.t,
            current,
            int(segs.turn_on[0]),
            int(segs.turn_on[1]),
            dt,
            event_end_idx=int(segs.pulse2_off),
        )
        base_lo, base_hi = (int(value) for value in base_window)
        top_lo, top_hi = (int(value) for value in top_window)
        if (
            base_hi < base_lo
            or top_lo < 0
            or top_hi < top_lo
            or base_lo >= n
            or top_lo >= n
        ):
            return None
        # A few captures declare the turn-on segment at the same sample as
        # the extraction peak.  The helper then has no pre-rise history inside
        # the declared segment; borrow only the immediately preceding raw Ic
        # samples for the display Base band so A still remains left of Ha.
        if int(peak_idx) <= int(base_lo):
            guard_n = max(1, int(round(30e-9 / dt)))
            base_hi = max(0, int(peak_idx) - guard_n)
            base_lo = max(0, base_hi - max(8, int(round(200e-9 / dt))))
        base_lo = max(0, min(base_lo, n - 1))
        base_hi = max(base_lo, min(base_hi, n - 1))
        top_lo = max(base_hi + 1, min(top_lo, n - 1))
        top_hi = max(top_lo, min(top_hi, n - 1))
        base_block = np.asarray(current[base_lo : base_hi + 1], dtype=np.float64)
        top_block = np.asarray(current[top_lo : top_hi + 1], dtype=np.float64)
        if len(base_block) == 0 or len(top_block) == 0:
            return None
        display_base = float(_plateau_mid_without_isolated_spikes(base_block))
        signed_top = float(_plateau_mid_without_isolated_spikes(top_block))
        a_idx, b_idx = stable_platform_cursor_range_indices(
            current[base_lo : top_hi + 1],
            0,
            base_hi - base_lo,
            top_lo - base_lo,
            top_hi - base_lo,
            dt,
            display_base,
            signed_top,
        )
        a_idx += base_lo
        b_idx += base_lo
        # The current-level window supplies Top but must not become a fixed
        # cursor delay.  Walk forward from the peak to the first complete quiet
        # band: light ringing yields a closer B, prolonged ringing moves it
        # later, and the next turn-off is a hard search boundary.
        search_end = min(n - 1, int(segs.pulse2_off) - max(3, int(round(50e-9 / dt))))
        event_span = max(abs(signed_top - display_base), 1.0)
        # Respect the trace's ordinary noise floor, but a reference window
        # still containing large ringing must not relax the settling test.
        reference_spread = min(
            float(np.nanpercentile(top_block, 95.0) - np.nanpercentile(top_block, 5.0)),
            0.10 * event_span,
        )
        adjacent_b_idx = first_post_edge_stable_band_center_index(
            current,
            int(peak_idx),
            search_end,
            dt,
            signed_top,
            event_span,
            reference_spread,
        )
        if adjacent_b_idx is not None and adjacent_b_idx > max(a_idx, int(peak_idx)):
            b_idx = int(adjacent_b_idx)
        # Keep the authoritative maximum inside the visible range for unusual
        # captures whose detected peak falls on a window edge, without moving
        # either endpoint outside its declared stable Ic band.
        if not int(a_idx) < int(peak_idx) < int(b_idx):
            if int(peak_idx) <= int(a_idx):
                candidates = np.arange(base_lo, min(base_hi, int(peak_idx) - 1) + 1)
                if len(candidates):
                    a_idx = int(
                        candidates[
                            int(np.argmin(np.abs(current[candidates] - display_base)))
                        ]
                    )
            if int(peak_idx) >= int(b_idx):
                candidates = np.arange(max(top_lo, int(peak_idx) + 1), top_hi + 1)
                if len(candidates):
                    b_idx = int(
                        candidates[
                            int(np.argmin(np.abs(current[candidates] - signed_top)))
                        ]
                    )
        # 2026-11-18: default A/B = authoritative Ic_on_max peak +/- 300 ns
        # inside the turn-on event window; Hb keeps the unchanged Base
        # reference, and the stable-platform bracket is only the fallback.
        # 2026-11-18: 物理阶段包络（Base→Top 稳定带）∪ 峰值 ±300ns。
        span = _stage_union_span_for_trace(
            self.bundle.t,
            self.bundle.dt,
            int(peak_idx),
            int(a_idx),
            int(b_idx),
            values=current,
            peak_value=abs(float(self.result.turn_on.ic_on_max)),
        )
        if span is not None:
            context = (int(span[0]), int(span[1]), float(signed_base))
            self._default_cursor_context_cache[cache_key] = context
            return context
        if not int(a_idx) < int(b_idx):
            return None
        context = (int(a_idx), int(b_idx), float(signed_base))
        self._default_cursor_context_cache[cache_key] = context
        return context

    def _rr_vrr_cursor_context(self) -> tuple[int, int, float] | None:
        """Vd stable Base before recovery rise through post-overshoot Top."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        cache_key = ("rr_vrr", id(self.bundle), id(self.result), self.profile.code)
        cached = self._default_cursor_context_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
        from dpt_extractor.metrics.plateau_level import (
            recovery_stable_cursor_range_indices,
        )

        vd = self.bundle.maybe_get(self.profile.v_diode)
        if vd is None:
            return None
        raw = np.asarray(vd, dtype=np.float64)
        logical = np.abs(raw)
        n = len(raw)
        if n < 2:
            return None
        segs = self.result.segments
        on0, on1 = segs.turn_on
        on0 = max(0, min(int(on0), n - 2))
        on1 = max(on0 + 1, min(int(on1), n - 1))
        context = self.result.dvdt_contexts.get(("反向恢复", "dv/dt"))
        if not isinstance(context, DvdtMeasurementContext):
            context = self._rr_dvdt_context()
        if context is None:
            return None
        base_v, top_v = float(context.base_v), float(context.top_v)
        peak_stop = max(on0 + 1, min(on1, n))
        if not np.any(np.isfinite(raw[on0:peak_stop])):
            return None
        peak_idx = on0 + int(np.nanargmax(raw[on0:peak_stop]))
        dt = max(float(self.bundle.dt), 1e-15)
        # The turn-on segment can already start on Vd's rise.  Include only
        # adjacent pre-edge history and stop before the next switching event.
        # These are search bounds, not a new viewport or Vrr measurement range.
        pre_lo = max(
            0,
            int(segs.pulse1_off) + 1,
            min(on0, int(segs.pulse2_on) - int(round(700e-9 / dt))),
        )
        post_hi = min(n - 1, int(segs.pulse2_off) - max(1, int(round(50e-9 / dt))))
        stable_range = recovery_stable_cursor_range_indices(
            logical,
            pre_lo,
            peak_idx,
            post_hi,
            dt,
            base_v,
            top_v,
            bound_post_noise_to_pre=True,
        )
        if stable_range is None:
            # A synthetic/short capture may end on the Vd rise and therefore
            # contain no complete post-edge Top band.  Keep a display-only
            # event bracket in that case; real captures with a complete
            # settling rail continue to use the strict stable-band result.
            if peak_idx >= post_hi - max(2, int(round(20e-9 / dt))):
                a_idx = min(max(pre_lo, on0), post_hi - 1)
                b_idx = max(a_idx + 1, min(post_hi, peak_idx))
                sign_block = raw[max(0, b_idx - max(2, int(60e-9 / dt))) : min(n, b_idx + 1)]
                sign_ref = float(np.nanmedian(sign_block)) if len(sign_block) else float(raw[b_idx])
                signed_top = float(np.copysign(abs(top_v), sign_ref or 1.0))
                cursor_context = (int(a_idx), int(b_idx), signed_top)
                self._default_cursor_context_cache[cache_key] = cursor_context
                return cursor_context
            return None
        a_idx, b_idx = stable_range
        radius = max(2, int(60e-9 / dt))
        sign_block = raw[max(0, b_idx - radius) : min(n, b_idx + radius + 1)]
        sign_ref = float(np.nanmedian(sign_block)) if len(sign_block) else float(raw[b_idx])
        signed_top = float(np.copysign(abs(top_v), sign_ref or 1.0))
        # 2026-11-18: default A/B = authoritative Vrr peak +/- 300 ns inside
        # the turn-on event window; the signed Top reference (third value) is
        # computed from the stable rail above and stays unchanged.  The
        # stable-platform bracket is only the degenerate fallback.
        # 2026-11-18: 物理阶段包络（Base→Top 稳定带）∪ 峰值 ±300ns。
        span = _stage_union_span_for_trace(
            self.bundle.t,
            self.bundle.dt,
            int(peak_idx),
            int(stable_range[0]),
            int(stable_range[1]),
            values=raw,
            peak_value=float(self.result.reverse_recovery.vrr),
        )
        if span is not None:
            a_idx, b_idx = int(span[0]), int(span[1])
        cursor_context = (int(a_idx), int(b_idx), signed_top)
        self._default_cursor_context_cache[cache_key] = cursor_context
        return cursor_context

    def _rr_irr_cursor_context(
        self,
    ) -> tuple[int, int, float, int, float] | None:
        """Irr forward stable band through the recovered Base, with fixed peak."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        cache_key = ("rr_irr", id(self.bundle), id(self.result), self.profile.code)
        cached = self._default_cursor_context_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
        from dpt_extractor.metrics.recovery_power import (
            RecoveryCurrentInterval,
            recovery_current_stable_interval,
        )
        from dpt_extractor.metrics.irr_measure import default_irr_trr_measure
        from dpt_extractor.models.waveform import bundle_reverse_recovery_current

        irr = np.asarray(
            bundle_reverse_recovery_current(self.bundle, self.profile),
            dtype=np.float64,
        )
        didt_context = self.result.didt_contexts.get(("反向恢复", "di/dt"))
        stable = recovery_current_stable_interval(
            self.bundle.t, irr, self.result.segments, self.bundle.dt,
            forward_hint=(
                float(didt_context.forward_a)
                if isinstance(didt_context, RrDidtMeasurementContext) else None
            ),
        )
        if stable is None:
            # A zero-return recovery rail has identical Base/Top levels, so
            # the generic two-level crossing helper quite correctly has no
            # level pair to return.  The Irr display still needs the nearest
            # real bracket: use the excursion itself, then require a quiet
            # post-tail before accepting the visual-only fallback.  This does
            # not alter Irr/Trr/Pdmax extraction values.
            segs = self.result.segments
            rr0, rr1 = map(int, segs.reverse_recovery)
            marker = default_irr_trr_measure(
                self.bundle.t,
                irr,
                rr0,
                rr1,
                int(segs.pulse2_on),
                int(segs.turn_on[0]),
                int(segs.turn_on[1]),
                pulse2_off=int(segs.pulse2_off),
            )
            peak_idx = (
                int(marker.peak_idx)
                if marker is not None
                else max(rr0, min(rr1, rr0))
            )
            dt = max(float(self.bundle.dt), 1e-15)
            pre_lo = max(
                0,
                int(segs.pulse1_off) + 1,
                min(int(segs.turn_on[0]), int(segs.pulse2_on) - int(round(700e-9 / dt))),
            )
            pre_hi = min(
                peak_idx,
                pre_lo + max(8, int(round(200e-9 / dt))),
            )
            pre_band = irr[pre_lo:pre_hi]
            if pre_band.size >= 8 and np.all(np.isfinite(pre_band)):
                pre_level = float(np.median(pre_band))
                pre_spread = float(np.ptp(np.percentile(pre_band, [5.0, 95.0])))
                post_hi = min(
                    len(irr) - 1,
                    int(segs.pulse2_off) - max(1, int(round(50e-9 / dt))),
                )
                block = irr[pre_lo:post_hi + 1]
                excursion = float(np.nanmax(np.abs(block - pre_level)))
                threshold = max(2.0 * pre_spread, 0.01 * excursion, 1e-12)
                active = np.flatnonzero(np.abs(block - pre_level) > threshold)
                if active.size:
                    first = pre_lo + int(active[0])
                    last = pre_lo + int(active[-1])
                    tail = irr[last + 1:min(post_hi + 1, last + 1 + max(8, int(round(120e-9 / dt))))]
                    tail_spread = (
                        float(np.ptp(np.percentile(tail, [5.0, 95.0])))
                        if tail.size >= 8 and np.all(np.isfinite(tail))
                        else float("inf")
                    )
                    if (
                        first < peak_idx < last
                        and tail_spread <= max(2.0 * pre_spread, 0.02 * excursion, 1e-12)
                    ):
                        a_idx = max(pre_lo, first - 1)
                        b_idx = min(post_hi, last + 1)
                        if b_idx > a_idx:
                            post_band = irr[b_idx:min(post_hi + 1, b_idx + max(8, int(round(120e-9 / dt))))]
                            post_level = float(np.median(post_band)) if post_band.size else pre_level
                            stable = RecoveryCurrentInterval(
                                a_idx,
                                b_idx,
                                pre_level,
                                post_level,
                                peak_idx,
                            )
        if stable is None:
            return None
        peak_idx = stable.current_peak_idx
        stored_peak = abs(float(self.result.reverse_recovery.irr))
        if not np.isfinite(stored_peak) or stored_peak <= 0.0:
            stored_peak = abs(float(irr[peak_idx]))
        signed_peak = float(np.copysign(stored_peak, irr[peak_idx] or 1.0))
        # This A/B pair is also the extraction-owned Pdmax integration window
        # (result.power_contexts[('反向恢复', 'Pdmax')].current_interval), so it
        # must keep the stable forward->recovered bracket and is deliberately
        # NOT peak-centred here.  The Irr card's peak-centred default display
        # span is applied at the display layer only (see
        # _parameter_max_interval_indices), so the Pdmax number cannot move.
        context = (
            stable.a_idx, stable.b_idx, stable.post_level, peak_idx, signed_peak
        )
        self._default_cursor_context_cache[cache_key] = context
        return context

    def _turn_off_ic_off_max_default_peak_point(
        self,
    ) -> tuple[int, float] | None:
        """Return the unchanged extraction peak on the signed visible Ic trace."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        segs = self.result.segments
        t = self.bundle.t
        if len(t) < 2:
            return None
        calc_ic = np.asarray(
            bundle_total_current(self.bundle, self.profile), dtype=np.float64
        )
        cursor_ic = self._turn_off_ic_off_max_cursor_current()
        if cursor_ic is None:
            return None
        fall_window = self._turn_off_ic_off_max_fall_window_indices()
        fall_start, fall_end = (
            fall_window if fall_window is not None else segs.turn_off
        )
        fall_start = max(0, min(int(fall_start), len(t) - 1))
        fall_end = max(fall_start, min(int(fall_end), len(t) - 1))
        peak_slice = np.abs(calc_ic[fall_start : fall_end + 1])
        if len(peak_slice) == 0:
            return None
        peak_idx = fall_start + int(np.nanargmax(peak_slice))
        signed_peak = float(cursor_ic[peak_idx])
        stored_peak = abs(float(self.result.turn_off.ic_off_max))
        if np.isfinite(stored_peak) and stored_peak > 0.0:
            signed_peak = float(np.copysign(stored_peak, signed_peak or 1.0))
        return int(peak_idx), float(signed_peak)

    def _turn_on_ic_on_max_default_peak_point(
        self,
        *,
        numeric_window: tuple[int, int] | None = None,
    ) -> tuple[int, float] | None:
        """Return the unchanged Ic_on_max extraction peak on the visible trace."""

        if self.bundle is None or self.result is None:
            return None
        from dpt_extractor.models.waveform import bundle_total_current

        window = numeric_window or self._turn_on_ic_max_numeric_window_indices()
        cursor_ic = self._turn_off_ic_off_max_cursor_current()
        if window is None or cursor_ic is None:
            return None
        calc_ic = np.asarray(
            bundle_total_current(self.bundle, self.profile), dtype=np.float64
        )
        i0 = max(0, min(int(window[0]), len(calc_ic) - 1))
        i1 = max(i0, min(int(window[1]), len(calc_ic) - 1))
        block = np.abs(calc_ic[i0 : i1 + 1])
        if len(block) == 0:
            return None
        peak_idx = i0 + int(np.nanargmax(block))
        signed_peak = float(cursor_ic[peak_idx])
        stored_peak = abs(float(self.result.turn_on.ic_on_max))
        if np.isfinite(stored_peak) and stored_peak > 0.0:
            signed_peak = float(np.copysign(stored_peak, signed_peak or 1.0))
        return int(peak_idx), signed_peak

    def _extreme_display_span_indices(
        self,
        peak_idx: int,
        lo: int,
        hi: int,
    ) -> tuple[int, int] | None:
        """Shared peak-centred default A/B interval for extreme/max cards.

        2026-11-18 user requirement: every card whose numeric value is the
        extreme of a signal inside its default A/B interval must place that
        interval 300 ns on either side of the authoritative peak instead of
        pinning it to an event-window edge.  Callers pass the authoritative
        peak index (see ``_default_extreme_peak_point``) plus the card's own
        event window; the helper clips, narrows proportionally and keeps
        ``A < B``.  New extreme cards must call this helper.
        """

        if self.bundle is None:
            return None
        return _extreme_display_span_for_trace(
            self.bundle.t, self.bundle.dt, peak_idx, lo, hi
        )

    def _default_extreme_peak_point(
        self, section: str, name: str
    ) -> tuple[int, float] | None:
        """Extraction-owned default peak point, independent of display A/B."""

        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        if section == "关断过程" and name == "Ic_off_max":
            return self._turn_off_ic_off_max_default_peak_point()
        if section == "开通" and name == "Ic_on_max":
            return self._turn_on_ic_on_max_default_peak_point()

        t = self.bundle.t
        n = len(t)
        if n == 0:
            return None
        segs = self.result.segments
        if section == "关断过程" and name == "Vce_off_max":
            values = np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64)
            i0, i1 = segs.turn_off
            i0 = max(0, min(int(i0), n - 1))
            i1 = max(i0 + 1, min(int(i1), n))
            idx = i0 + int(np.nanargmax(values[i0:i1]))
            return idx, float(self.result.turn_off.vce_off_max)
        if section == "开通" and name == "Vce_on_max":
            from dpt_extractor.models.waveform import bundle_total_current

            vce = np.asarray(self.bundle.get(self.profile.vce), dtype=np.float64)
            vge = self.bundle.get(self.profile.vge)
            ic = bundle_total_current(self.bundle, self.profile)
            top_v = turn_on_vce_top_from_ic_rise(
                ic, vce, segs.pulse2_on, segs.pulse2_off, self.bundle.dt
            )
            w0, w1 = turn_on_vce_on_max_window_indices(
                t,
                vge,
                vce,
                segs.turn_on[0],
                segs.turn_on[1],
                segs.pulse2_on,
                segs.pulse2_off,
                self.bundle.dt,
                top_v,
            )
            w0 = max(0, min(int(w0), n - 1))
            w1 = max(w0, min(int(w1), n - 1))
            idx = w0 + int(np.nanargmax(vce[w0 : w1 + 1]))
            return idx, float(self.result.turn_on.vce_on_max)
        if section == "反向恢复" and name == "Irr":
            context = self._rr_irr_cursor_context()
            if context is None:
                return None
            return int(context[3]), float(context[4])
        if section == "反向恢复" and name == "Vrr":
            vd = self.bundle.maybe_get(self.profile.v_diode)
            if vd is None:
                return None
            values = np.asarray(vd, dtype=np.float64)
            i0, i1 = segs.turn_on
            i0 = max(0, min(int(i0), n - 1))
            i1 = max(i0 + 1, min(int(i1), n))
            idx = i0 + int(np.nanargmax(values[i0:i1]))
            return idx, float(self.result.reverse_recovery.vrr)
        return None

    def _default_extreme_reference(self, section: str, name: str) -> float | None:
        if section == "关断过程" and name == "Ic_off_max":
            context = self._turn_off_ic_off_max_cursor_context()
            return None if context is None else float(context[2])
        if section == "关断过程" and name == "Vce_off_max":
            context = self._turn_off_vce_off_max_cursor_context()
            return None if context is None else float(context[2])
        if section == "开通" and name == "Ic_on_max":
            context = self._turn_on_ic_on_max_cursor_context()
            return None if context is None else float(context[2])
        if section == "开通" and name == "Vce_on_max":
            context = self._turn_on_vce_stable_cursor_context()
            return None if context is None else float(context[2])
        if section == "反向恢复" and name == "Vrr":
            context = self._rr_vrr_cursor_context()
            return None if context is None else float(context[2])
        return None

    def _set_default_extreme_horizontal_lines(self, section: str, name: str) -> bool:
        """Bind Ha/Hb to the stored peak and its declared stable reference."""

        if self.bundle is None:
            return False
        point = self._default_extreme_peak_point(section, name)
        reference = self._default_extreme_reference(section, name)
        if point is None or reference is None:
            return False
        peak_idx, peak_value = point
        channel = self._channel_for_param(section, name)
        self.wave_plot.set_interval_peak_horizontal(peak_value, channel=channel)
        self.wave_plot.set_cursor_auxiliary_point(
            channel,
            float(self.bundle.t[peak_idx] * 1e6),
            peak_value,
        )
        self.wave_plot.set_interval_base_horizontal(reference, channel=channel)
        return True

    def _parameter_max_interval_indices(
        self, section: str, name: str
    ) -> tuple[int, int] | None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        segs = self.result.segments
        t = self.bundle.t
        n = len(t)
        if n == 0:
            return None

        def _clip_pair(a: int, b: int) -> tuple[int, int]:
            i0 = max(0, min(int(a), n - 1))
            i1 = max(i0, min(int(b), n - 1))
            return i0, i1

        if section == "关断过程" and name == "Ic_off_max":
            context = self._turn_off_ic_off_max_cursor_context()
            if context is not None:
                return _clip_pair(context[0], context[1])
            return _clip_pair(*segs.turn_off)

        if section == "关断过程" and name == "Vce_off_max":
            context = self._turn_off_vce_off_max_cursor_context()
            return None if context is None else _clip_pair(context[0], context[1])

        if section == "开通" and name == "Ic_on_max":
            context = self._turn_on_ic_on_max_cursor_context()
            return None if context is None else _clip_pair(context[0], context[1])

        if section == "开通" and name == "Vce_on_max":
            context = self._turn_on_vce_on_max_cursor_context()
            return None if context is None else _clip_pair(context[0], context[1])

        if section == "反向恢复" and name == "Vrr":
            context = self._rr_vrr_cursor_context()
            return None if context is None else _clip_pair(context[0], context[1])

        if section == "反向恢复" and name == "Irr":
            context = self._rr_irr_cursor_context()
            if context is None:
                return None
            # The Irr card's default A/B is the peak-centred display span; the
            # context keeps the stable bracket because Pdmax integrates over
            # that same interval and must not move.
            # 2026-11-18 (P1-2): 物理阶段包络（前向稳定平台→恢复 Base）∪
            # 峰值 ±300ns；峰值是有符号 I_RM，必须留在窗口内且数值不变。
            span = _stage_union_span_for_trace(
                t,
                self.bundle.dt,
                int(context[3]),
                int(context[0]),
                int(context[1]),
            )
            if span is None:
                return _clip_pair(context[0], context[1])
            return _clip_pair(span[0], span[1])

        return None

    def _parameter_interval_us(self, section: str, name: str) -> tuple[float, float] | None:
        if self.bundle is None or self.result is None or self.result.segments is None:
            return None
        if self._metric_unavailable(section, name):
            return None
        t = self.bundle.t
        segs = self.result.segments

        if self.result.short_circuit_mode and section == "短路过程":
            if name in {
                "短路电流Imax",
                "短路能量Esc_本管",
                "短路能量Esc_对管",
            }:
                cursors = self._short_circuit_ic_default_cursors()
                if cursors is not None:
                    t_a_us, t_b_us, _hb, _ha = cursors
                    return t_a_us, t_b_us
            if name == "短路时间Tsc":
                cursors = self._short_circuit_tsc_cursors()
                if cursors is not None:
                    t_a_us, t_b_us, _hb, _ha = cursors
                    return t_a_us, t_b_us
            if name == "应力Vpeak_本管":
                cursors = self._short_circuit_vpeak_default_cursors(self.profile.vce)
                if cursors is not None:
                    t_a_us, t_b_us, _hb, _ha = cursors
                    return t_a_us, t_b_us
            if name == "应力Vpeak_对管":
                cursors = self._short_circuit_vpeak_default_cursors(
                    self.profile.v_diode,
                    gate_channel=self.profile.vge,
                )
                if cursors is not None:
                    t_a_us, t_b_us, _hb, _ha = cursors
                    return t_a_us, t_b_us
            if name == "Desat动作时间":
                cursors = self._short_circuit_desat_default_cursors()
                if cursors is not None:
                    t_a_us, t_b_us, _hb, _ha = cursors
                    return t_a_us, t_b_us
                return None
            i0, i1 = segs.turn_off
            return t[i0] * 1e6, t[i1] * 1e6

        iec_interval = self._iec_timing_interval_us(section, name)
        if iec_interval is not None:
            return iec_interval

        # 直接窗口型参数
        if section == "关断过程" and name in {"Eoff", "Pmax", "Pdmax"}:
            cached = self._extracted_energy_context(section)
            if cached is not None:
                return cached.t_start * 1e6, cached.t_end * 1e6
            from dpt_extractor.models.waveform import bundle_total_current

            vce = self.bundle.get(self.profile.vce)
            i = bundle_total_current(self.bundle, self.profile)
            w = eoff_window_scope_example(
                t,
                i,
                vce,
                segs.turn_off[0],
                segs.turn_off[1],
                segs.pulse1_off,
                self.bundle.dt,
                pre_ns=self.cfg.energy.eoff_pre_ns,
                pulse1_on=segs.pulse1_on,
            )
            return w.t_start * 1e6, w.t_end * 1e6
        if section == "开通" and name in {"Eon", "Pmax", "Pdmax"}:
            cached = self._extracted_energy_context(section)
            if cached is not None:
                return cached.t_start * 1e6, cached.t_end * 1e6
            from dpt_extractor.models.waveform import bundle_total_current

            vce = self.bundle.get(self.profile.vce)
            i = bundle_total_current(self.bundle, self.profile)
            w = eon_window_scope_example(
                t,
                i,
                vce,
                segs.turn_on[0],
                segs.turn_on[1],
                segs.pulse2_on,
                self.bundle.dt,
                pulse1_off=segs.pulse1_off,
            )
            return w.t_start * 1e6, w.t_end * 1e6
        if (section, name) == ("反向恢复", "Pdmax"):
            context = self.result.power_contexts.get((section, name))
            if context is None:
                return None
            return context.t_start * 1e6, context.t_end * 1e6
        if (section, name) == ("反向恢复", "Err"):
            cached = self._extracted_energy_context(section)
            if cached is not None:
                return cached.t_start * 1e6, cached.t_end * 1e6
            from dpt_extractor.models.waveform import bundle_reverse_recovery_current

            irr_sig = bundle_reverse_recovery_current(self.bundle, self.profile)
            rr0, rr1 = segs.reverse_recovery
            completed = self._rr_measurement_window_indices()
            rr_context_i1 = completed[2] if completed is not None else rr1
            markers = err_energy_markers(
                t,
                irr_sig,
                self.bundle.get(self.profile.v_diode),
                rr0,
                rr_context_i1,
                self.bundle.dt,
                i_search_end=segs.turn_on[1],
                vge=self.bundle.get(self.profile.vge),
                pulse1_off=segs.pulse1_off,
                pulse2_on=segs.pulse2_on,
                pulse2_off=segs.pulse2_off,
                dc_current=self.result.idc,
                lower_bridge_irr_from_ic_minus_il=self.profile.irr_from_ic_minus_il,
            )
            w = markers.as_integration_window()
            return w.t_start * 1e6, w.t_end * 1e6

        max_interval = self._parameter_max_interval_indices(section, name)
        if max_interval is not None:
            i0, i1 = max_interval
            return t[i0] * 1e6, t[i1] * 1e6

        # 时间参数：用当前结果值近似定位
        if section == "关断过程":
            if name in {"Ic_off_max", "Vce_off_max", "Ls_off", "串扰电压"}:
                return t[segs.turn_off[0]] * 1e6, t[segs.turn_off[1]] * 1e6
            if name in {"dv/dt", "di/dt"}:
                return t[segs.turn_off[0]] * 1e6, t[segs.turn_off[1]] * 1e6
        if section == "开通":
            if name in {"Ic_on_max", "Vce_on_max", "开通电流", "Ls_on", "串扰电压"}:
                return t[segs.turn_on[0]] * 1e6, t[segs.turn_on[1]] * 1e6
            if name in {"dv/dt", "di/dt"}:
                return t[segs.turn_on[0]] * 1e6, t[segs.turn_on[1]] * 1e6
        if section == "反向恢复":
            if name in {"Irr", "Vrr"}:
                if name == "Vrr":
                    return t[segs.turn_on[0]] * 1e6, t[segs.turn_on[1]] * 1e6
                return t[segs.reverse_recovery[0]] * 1e6, t[segs.reverse_recovery[1]] * 1e6
            if name == "Trr":
                trr_iv = self._default_trr_interval_us()
                if trr_iv is not None:
                    return trr_iv
                return t[segs.reverse_recovery[0]] * 1e6, t[segs.reverse_recovery[1]] * 1e6
            if name in {"dv/dt", "di/dt"}:
                completed = self._rr_measurement_window_indices()
                if completed is None:
                    return None
                i0, i1, _rr_context_i1, _extended = completed
                return t[i0] * 1e6, t[i1] * 1e6

        return None

    def _restore_manual_result_values_after_recalculation(
        self,
        previous: ExtractResult,
    ) -> None:
        """Keep valid hand-adjusted metrics materialized after re-extraction.

        Cursor caches and ``ExtractResult`` are two views of one user action.
        A non-reset recalculation may refresh automatic metrics, but it must not
        leave preserved manual cursors paired with default report values.
        Only fields owned by an existing manual cache are copied; every other
        freshly extracted metric remains untouched.
        """

        current = self.result
        if current is None or not self._manual_cursors_apply_to_current_waveform():
            return
        if bool(previous.short_circuit_mode) != bool(current.short_circuit_mode):
            return
        previous_pair = (
            int(previous.off_pulse_index),
            int(previous.on_pulse_index),
        )
        current_pair = (
            int(current.off_pulse_index),
            int(current.on_pulse_index),
        )
        if previous_pair != current_pair:
            return

        def _restore_metric_availability(section: str, name: str) -> None:
            key = (section, name)
            if previous.is_metric_unavailable(section, name):
                current.unavailable_metrics.add(key)
            else:
                current.unavailable_metrics.discard(key)

        intervals = set(self._manual_intervals)
        extremes = set(self._manual_extreme_values)
        energies = set(self._manual_energy)
        deltas = set(self._manual_delta_vce)
        dvdts = set(self._manual_dvdt)
        didts = set(self._manual_didt)
        short_current = set(self._manual_short_current)

        if current.short_circuit_mode:
            old_sc = previous.short_circuit
            new_sc = current.short_circuit
            manual_keys = intervals | extremes | short_current
            if ("短路过程", "短路电流Imax") in manual_keys:
                new_sc.ic_max = float(old_sc.ic_max)
                current.idc = float(previous.idc)
                current.idc_set = previous.idc_set
            if ("短路过程", "短路时间Tsc") in manual_keys:
                new_sc.tsc = float(old_sc.tsc)
                new_sc.tsc_start_us = old_sc.tsc_start_us
                new_sc.tsc_end_us = old_sc.tsc_end_us
                new_sc.tsc_range = str(old_sc.tsc_range)
            if ("短路过程", "短路能量Esc_本管") in manual_keys:
                new_sc.esc_dut = float(old_sc.esc_dut)
                new_sc.energy_dut_channel = str(old_sc.energy_dut_channel)
            if ("短路过程", "应力Vpeak_本管") in manual_keys:
                new_sc.vpeak_dut = float(old_sc.vpeak_dut)
            if ("短路过程", "短路能量Esc_对管") in manual_keys:
                new_sc.esc_other = float(old_sc.esc_other)
                new_sc.energy_other_channel = str(old_sc.energy_other_channel)
            if ("短路过程", "应力Vpeak_对管") in manual_keys:
                new_sc.vpeak_other = float(old_sc.vpeak_other)
            if ("短路过程", "Desat动作时间") in manual_keys:
                new_sc.desat_time = old_sc.desat_time
                new_sc.desat_range = str(old_sc.desat_range)
            return

        old_off, new_off = previous.turn_off, current.turn_off
        old_on, new_on = previous.turn_on, current.turn_on
        old_rr, new_rr = previous.reverse_recovery, current.reverse_recovery

        off_delta_manual = ("关断过程", "ΔVce") in deltas
        off_didt_manual = ("关断过程", "di/dt") in didts
        off_ls_manual = ("关断过程", "Ls_off") in intervals
        if off_delta_manual:
            new_off.delta_vce = float(old_off.delta_vce)
        if ("关断过程", "Ic_off_max") in intervals | extremes:
            new_off.ic_off_max = float(old_off.ic_off_max)
        if ("关断过程", "Vce_off_max") in intervals | extremes:
            new_off.vce_off_max = float(old_off.vce_off_max)
        if ("关断过程", "dv/dt") in dvdts:
            new_off.dvdt = float(old_off.dvdt)
            new_off.dvdt_range = str(old_off.dvdt_range)
        if off_didt_manual:
            new_off.didt = float(old_off.didt)
            new_off.didt_range = str(old_off.didt_range)
            _restore_metric_availability("关断过程", "di/dt")

        off_timing_keys = {
            ("关断过程", "Toff"),
            ("关断过程", "Td_off"),
            ("关断过程", "Tf"),
        }
        if intervals & off_timing_keys:
            new_off.toff = float(old_off.toff)
            new_off.td_off = float(old_off.td_off)
            new_off.tf = float(old_off.tf)
        if ("关断过程", "串扰电压") in intervals:
            new_off.crosstalk_v = float(old_off.crosstalk_v)
            new_off.crosstalk_vmax = float(old_off.crosstalk_vmax)
            new_off.crosstalk_vmin = float(old_off.crosstalk_vmin)
        if (
            ("关断过程", "Pmax") in intervals
            or ("关断过程", "Eoff") in energies
        ):
            new_off.pmax = float(old_off.pmax)
        if ("关断过程", "Eoff") in energies:
            new_off.eoff = float(old_off.eoff)

        on_delta_manual = ("开通", "ΔVce") in deltas
        on_didt_manual = ("开通", "di/dt") in didts
        on_ls_manual = ("开通", "Ls_on") in intervals
        if on_delta_manual:
            new_on.delta_vce = float(old_on.delta_vce)
        if ("开通", "Ic_on_max") in intervals | extremes:
            new_on.ic_on_max = float(old_on.ic_on_max)
        if ("开通", "Vce_on_max") in intervals | extremes:
            new_on.vce_on_max = float(old_on.vce_on_max)
        if self._manual_turn_on_current is not None:
            new_on.turn_on_current = float(old_on.turn_on_current)
        if ("开通", "dv/dt") in dvdts:
            new_on.dvdt = float(old_on.dvdt)
            new_on.dvdt_range = str(old_on.dvdt_range)
        if on_didt_manual:
            new_on.didt = float(old_on.didt)
            new_on.didt_range = str(old_on.didt_range)
            _restore_metric_availability("开通", "di/dt")

        on_timing_keys = {
            ("开通", "Ton"),
            ("开通", "Td_on"),
            ("开通", "Tr"),
        }
        if intervals & on_timing_keys:
            new_on.ton = float(old_on.ton)
            new_on.td_on = float(old_on.td_on)
            new_on.tr = float(old_on.tr)
        if ("开通", "串扰电压") in intervals:
            new_on.crosstalk_v = float(old_on.crosstalk_v)
            new_on.crosstalk_vmax = float(old_on.crosstalk_vmax)
            new_on.crosstalk_vmin = float(old_on.crosstalk_vmin)
        if ("开通", "Pmax") in intervals or ("开通", "Eon") in energies:
            new_on.pmax = float(old_on.pmax)
        if ("开通", "Eon") in energies:
            new_on.eon = float(old_on.eon)

        if ("反向恢复", "Irr") in intervals:
            new_rr.irr = float(old_rr.irr)
        if self._manual_trr_measure is not None:
            new_rr.trr = float(old_rr.trr)
        if ("反向恢复", "Vrr") in intervals | extremes:
            new_rr.vrr = float(old_rr.vrr)
        if ("反向恢复", "dv/dt") in dvdts:
            new_rr.dvdt_max = float(old_rr.dvdt_max)
            new_rr.dvdt_range = str(old_rr.dvdt_range)
        if ("反向恢复", "di/dt") in didts:
            new_rr.didt_irr = float(old_rr.didt_irr)
            new_rr.didt_range = str(old_rr.didt_range)
            _restore_metric_availability("反向恢复", "di/dt")
        if ("反向恢复", "Pdmax") in intervals | extremes:
            new_rr.pdmax = float(old_rr.pdmax)
            _restore_metric_availability("反向恢复", "Pdmax")
        if ("反向恢复", "Err") in energies:
            new_rr.err = float(old_rr.err)

        # DeltaVce calibrates the Ls voltage amplitude.  A manual di/dt cursor
        # changes the automatic integration boundary, while a dedicated Ls A/B
        # edit owns that boundary directly.
        if off_didt_manual or off_ls_manual:
            _restore_metric_availability("关断过程", "Ls_off")
            new_off.ls_off = (
                0.0
                if current.is_metric_unavailable("关断过程", "Ls_off")
                else float(old_off.ls_off)
            )
        elif off_delta_manual:
            context = self._commutation_inductance_context("关断过程")
            new_off.ls_off = float(context.value_nh) if context is not None else 0.0
            if context is None:
                current.unavailable_metrics.add(("关断过程", "Ls_off"))
            else:
                current.unavailable_metrics.discard(("关断过程", "Ls_off"))
        if on_didt_manual or on_ls_manual:
            _restore_metric_availability("开通", "Ls_on")
            new_on.ls_on = (
                0.0
                if current.is_metric_unavailable("开通", "Ls_on")
                else float(old_on.ls_on)
            )
        elif on_delta_manual:
            context = self._commutation_inductance_context("开通")
            new_on.ls_on = float(context.value_nh) if context is not None else 0.0
            if context is None:
                current.unavailable_metrics.add(("开通", "Ls_on"))
            else:
                current.unavailable_metrics.discard(("开通", "Ls_on"))

    def _recalculate(
        self,
        *,
        reset_manual: bool = False,
        restore_active_metric_context: bool = True,
    ) -> None:
        if self.bundle is None:
            QMessageBox.warning(self, "提示", "请先打开波形文件")
            return
        self._default_cursor_context_cache.clear()
        self._sync_plot_math_to_bundle()
        try:
            self.cfg.slope_ranges = dict(self._slope_ranges)
            if parse_test_mode(self.cfg.test_mode.mode) == TestMode.OFFSET_MEASUREMENT:
                if reset_manual:
                    self._clear_manual_adjustments()
                self._enter_offset_measurement_mode()
                return
            active_param = (
                self._active_slope_param
                if restore_active_metric_context
                else None
            )
            active_metric = (
                self.result_table._active_metric
                if restore_active_metric_context
                else None
            )
            if reset_manual:
                self._clear_manual_adjustments()
                active_param = None
            previous_result = deepcopy(self.result) if self.result is not None else None
            try:
                self.result = run_extraction(self.bundle, self.profile, self.cfg)
            except Exception as exc:
                self.result = None
                self._clear_manual_adjustments(reset_plot=False)
                self.wave_plot.plot_waveforms(self.bundle, self.profile, None)
                mode_label = MODE_UI_LABELS[parse_test_mode(self.cfg.test_mode.mode)]
                self.result_table.set_mode_placeholder(
                    mode_label,
                    self._extraction_placeholder_detail(
                        str(exc),
                        source_kind=self.bundle.meta.source_kind,
                    ),
                )
                self.statusBar().showMessage(
                    f"{mode_label}：参数未计算，波形已保留"
                )
                return

            pulse_pair_changed = bool(
                previous_result is not None
                and not previous_result.short_circuit_mode
                and not self.result.short_circuit_mode
                and (
                    int(previous_result.off_pulse_index),
                    int(previous_result.on_pulse_index),
                )
                != (
                    int(self.result.off_pulse_index),
                    int(self.result.on_pulse_index),
                )
            )
            if pulse_pair_changed:
                # Manual card state belongs to one concrete measurement pair.
                # A different pair starts from its own automatic result instead
                # of inheriting cursor caches or report values from the old pair.
                self._clear_manual_adjustments(reset_plot=False)

            if previous_result is not None and not pulse_pair_changed:
                self._restore_manual_result_values_after_recalculation(
                    previous_result
                )
            # Sync the report condition only after manual values have been
            # rematerialized; otherwise a non-reset extraction leaves the
            # picture condition at the automatic Imax while the data row uses
            # the restored hand-adjusted value.
            self._apply_detected_short_imax(self.result)
            self.result_table.set_result(self.result)
            if self.result.detected_pulse_count > 0:
                self._update_pulse_toolbar(
                    self.result.detected_pulse_count,
                    self.result.off_pulse_index,
                    self.result.on_pulse_index,
                )
            self.result_table.setMaximumWidth(
                self.result_table.preferred_panel_width()
            )
            if not self._splitter_user_moved:
                self._sync_splitter_sizes()
            self.wave_plot.plot_waveforms(self.bundle, self.profile, self.result)
            if active_param is not None and self._manual_cursors_apply_to_current_waveform():
                section, name = active_param
                self._on_value_clicked(section, name)
                owned_window = self._stored_parameter_local_view((section, name))
                if owned_window is not None:
                    self.wave_plot.restore_local_x_window_us(owned_window)
            elif active_metric is not None:
                # Replotting installs the default global cursor context while
                # the result table keeps its selected row.  Restore that row's
                # complete parameter context so A/B/Ha/Hb and the readout still
                # belong to the active card.  Unavailable rows intentionally
                # restore the empty parameter context in _on_value_clicked().
                self._on_value_clicked(*active_metric)
                owned_window = self._stored_parameter_local_view(active_metric)
                if owned_window is not None:
                    self.wave_plot.restore_local_x_window_us(owned_window)

            if self.result.short_circuit_mode:
                sc = self.result.short_circuit
                vdc_disp = self.result.vdc_set if self.result.vdc_set is not None else self.result.vdc
                self.statusBar().showMessage(
                    f"短路工况  Udc={vdc_disp:.1f} V  Imax={sc.ic_max:.0f} A  |  "
                    f"Tsc={sc.tsc:.3f} us  Esc本管={sc.esc_dut:.3f} J  Esc对管={sc.esc_other:.3f} J"
                )
                return

            off, on, rr = self.result.turn_off, self.result.turn_on, self.result.reverse_recovery
            vdc_disp = self.result.vdc_set if self.result.vdc_set is not None else self.result.vdc
            idc_disp = off.ic_off_max
            if self.result.single_pulse_mode:
                msg = (
                    f"单脉冲工况  Vdc={vdc_disp:.1f} V  Idc={idc_disp:.0f} A  |  "
                    f"Eoff={off.eoff:.3f} mJ  |  Ic_off={off.ic_off_max:.0f} A"
                )
            else:
                msg = (
                    f"Vdc={vdc_disp:.1f} V  Idc={idc_disp:.0f} A  |  "
                    f"Eoff={off.eoff:.3f} mJ  Eon={on.eon:.3f} mJ  Err={rr.err:.3f} mJ  |  "
                    f"Ic_off={off.ic_off_max:.0f} A  Irr={rr.irr:.1f} A"
                )
            self.statusBar().showMessage(msg)
        except Exception as e:
            QMessageBox.critical(self, "提取失败", str(e))

    def _update_report_template_tooltip(self) -> None:
        if self._report_template_source_path is None:
            tip = "加载完整报告模板源；未加载时使用内置数据模板生成新报告"
        else:
            tip = f"当前报告模板源:\n{self._report_template_source_path}"
        self.btn_select_report_template.setToolTip(tip)

    def _update_report_output_tooltip(self) -> None:
        if self._report_output_path is None:
            tip = "选择当前项目的报告文件路径；写入时会记住并复用"
        else:
            tip = f"当前项目报告文件:\n{self._report_output_path}"
        self.btn_select_report_output.setToolTip(tip)

    def _select_report_template(self) -> None:
        fallback = (
            self._report_template_source_path.parent
            if self._report_template_source_path is not None
            else Path(self._current_path).parent
            if self._current_path
            else Path.home()
        )
        path, _ = QFileDialog.getOpenFileName(
            self,
            "加载报告模板源",
            str(fallback),
            "Excel 报告 (*.xlsx);;All (*)",
        )
        if not path:
            return
        selected = Path(path)
        if _same_report_path(selected, self._report_output_path):
            QMessageBox.warning(
                self,
                "模板位置不可用",
                "报告模板源不能与当前项目报告文件相同，请先选择另一个模板或报告位置。",
            )
            return
        self._report_template_source_path = selected
        set_report_template_source_path(selected)
        self._update_report_template_tooltip()
        self.statusBar().showMessage(
            f"已加载报告模板源: {selected.name}",
            3500,
        )

    def _select_report_output_path(self) -> bool:
        suggested = self._report_output_path or self._suggest_report_output_path()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "选择项目报告文件",
            save_dialog_initial_path(suggested),
            "Excel 报告 (*.xlsx)",
        )
        if not path:
            return False
        selected = Path(path)
        if selected.suffix.lower() != ".xlsx":
            selected = selected.with_suffix(".xlsx")
        template = self._current_report_template_source()
        if _same_report_path(selected, template):
            QMessageBox.warning(
                self,
                "报告位置不可用",
                "项目报告文件不能与报告模板源文件相同，请选择另一个保存位置。",
            )
            return False
        self._report_output_path = selected
        set_report_output_path(selected)
        set_last_export_path(selected)
        self._update_report_output_tooltip()
        self.statusBar().showMessage(f"已设置项目报告文件: {selected.name}", 3500)
        return True

    def _safe_report_image_name(self, section: str, name: str, index: int) -> str:
        raw = f"{index:02d}_{section}_{name}.png"
        return re.sub(r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "_", raw)

    def _report_plot_capture_size(self) -> QSize:
        return QSize(REPORT_PLOT_CAPTURE_SIZE)

    def _report_target_screen_width_px(self) -> int | None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return None
        return max(1, int(screen.availableGeometry().width()))

    def _save_report_plot_capture(self, path: Path, size: QSize) -> None:
        target = self.wave_plot
        if size.width() <= 0 or size.height() <= 0:
            raise ValueError("报告截图尺寸必须大于 0")

        # 直接抓取当前可见波形，再仅在内存中缩放/留边。不要通过 setFixedSize
        # 改变布局；报告逐参数截图期间只允许波形视窗变化，主窗口几何尺寸必须稳定。
        source = target.grab()
        if source.isNull() or source.width() <= 0 or source.height() <= 0:
            raise RuntimeError("报告波形截图失败：未能获取可见波形")
        if source.width() < 320 or source.height() < 200:
            raise RuntimeError(
                "报告波形截图失败：可见波形区域过小，无法确认光标和波形内容"
            )

        # 防止隐藏/未完成绘制的控件产生尺寸正常但实际只有纯色背景的 PNG。
        # 缩到小预览后抽样即可，避免报告逐参数截图时增加明显开销。
        preview = source.scaled(
            QSize(64, 48),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        ).toImage()
        sampled_colors: dict[tuple[int, int, int], int] = {}
        min_luma, max_luma = 255, 0
        opaque_samples = 0
        for py in range(preview.height()):
            for px in range(preview.width()):
                color = preview.pixelColor(px, py)
                if color.alpha() == 0:
                    continue
                rgb = (color.red(), color.green(), color.blue())
                sampled_colors[rgb] = sampled_colors.get(rgb, 0) + 1
                opaque_samples += 1
                luma = (54 * rgb[0] + 183 * rgb[1] + 19 * rgb[2]) // 256
                min_luma = min(min_luma, luma)
                max_luma = max(max_luma, luma)
        # 不能把“颜色种类少”直接等同为空白：正常未载入波形的完整控件只有
        # 少量主题色，高 DPI 测试替身也可能是单一的非背景色。仅当画面近乎
        # 纯色，并且主色确实是波形控件的已知背景色时才判为空白。
        dominant_rgb = (
            max(sampled_colors.items(), key=lambda item: item[1])[0]
            if sampled_colors
            else None
        )
        dominant_ratio = (
            sampled_colors[dominant_rgb] / opaque_samples
            if dominant_rgb is not None and opaque_samples > 0
            else 1.0
        )
        luma_span = max_luma - min_luma if opaque_samples > 0 else 0
        nearly_solid = (
            opaque_samples == 0
            or dominant_ratio >= 0.995
            or (len(sampled_colors) <= 4 and luma_span <= 8)
        )
        blank_backgrounds = (
            (0, 0, 0),
            (17, 18, 31),  # WaveformPlotRoot
            (21, 21, 21),  # overview plot
            (16, 17, 26),  # channel strip
        )

        def _near_blank_background(rgb: tuple[int, int, int] | None) -> bool:
            if rgb is None:
                return True
            return any(
                max(abs(rgb[idx] - bg[idx]) for idx in range(3)) <= 4
                for bg in blank_backgrounds
            )

        if nearly_solid and _near_blank_background(dominant_rgb):
            raise RuntimeError(
                "报告波形截图失败：截图仅包含空白或纯色背景，请等待波形绘制完成"
            )
        # grab() 在高 DPI 屏幕上携带设备像素比；报告 PNG 以固定物理像素输出，
        # 合成前归一到 DPR=1，避免 125%/150% 缩放时内容再次缩小并偏离中心。
        source.setDevicePixelRatio(1.0)

        canvas = QPixmap(size)
        canvas.fill(QColor("#11121f"))
        scaled = source.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = (size.width() - scaled.width()) // 2
        y = (size.height() - scaled.height()) // 2
        painter = QPainter(canvas)
        try:
            painter.drawPixmap(x, y, scaled)
        finally:
            painter.end()

        if not canvas.save(str(path), "PNG"):
            raise RuntimeError(f"报告波形截图保存失败：{path.name}")
        if not path.is_file() or path.stat().st_size <= 0:
            raise RuntimeError(f"报告波形截图不完整：{path.name}")

    def _snapshot_report_manual_state(self) -> dict[str, object]:
        return {
            name: deepcopy(getattr(self, name))
            for name in _REPORT_MANUAL_STATE_ATTRS
        }

    def _commit_report_submission_state(self) -> None:
        """Freeze the operator-visible calibration at the report boundary."""

        # Normal mouse release already committed the value.  This is a final
        # event-ordering guard for a cursor whose visible position changed just
        # before the report button received the click.
        self.wave_plot.commit_pending_interaction_for_report()

        # Parameter pages are operator-owned display state too.  The regular
        # table-click path stores the page when leaving a card, but the active
        # card may go directly from manual pan/zoom to ``写入报告``.
        active_metric = self.result_table._active_metric
        local_window = self.wave_plot.current_local_x_window_us()
        if active_metric is not None and local_window is not None:
            self._store_parameter_local_view(active_metric, local_window)

        manual_measurement_state = any(
            (
                self._manual_intervals,
                self._manual_extreme_values,
                self._manual_extreme_references,
                self._manual_short_current,
                self._manual_energy,
                self._manual_delta_vce,
                self._manual_dvdt,
                self._manual_didt,
            )
        ) or any(
            value is not None
            for value in (
                self._manual_turn_on_current,
                self._manual_trr_measure,
            )
        )
        if manual_measurement_state and not self._manual_cursors_apply_to_current_waveform():
            # A mismatched manual cache must never silently degrade to the
            # automatic result.  Abort the report and let the operator return
            # to the calibrated waveform/pulse pair instead.
            raise RuntimeError(
                "检测到手动校准光标不属于当前波形或当前脉冲组合，已取消写入报告；"
                "请返回手动校准的数据页后重新写入。"
            )

    def _current_report_page_state(self) -> _ReportPageState:
        return _ReportPageState(
            bundle=self.bundle,
            profile=self.profile,
            cfg=self.cfg,
            result=self.result,
            slope_ranges=dict(self._slope_ranges),
            manual_state=self._snapshot_report_manual_state(),
            active_metric=deepcopy(self.result_table._active_metric),
            active_slope_param=deepcopy(self._active_slope_param),
            display_state=deepcopy(self.wave_plot.snapshot_report_display_state()),
        )

    def _apply_report_page_state(self, page: _ReportPageState) -> None:
        self.bundle = page.bundle
        self.profile = page.profile
        self.cfg = page.cfg
        self.result = page.result
        self._slope_ranges = deepcopy(page.slope_ranges)
        for name in _REPORT_MANUAL_STATE_ATTRS:
            if name in page.manual_state:
                setattr(self, name, deepcopy(page.manual_state[name]))
        self.result_table.set_slope_ranges(self._slope_ranges)
        if self.result is not None:
            self.result_table.set_result(self.result)
        else:
            mode_label = MODE_UI_LABELS[parse_test_mode(self.cfg.test_mode.mode)]
            self.result_table.set_mode_placeholder(mode_label, "当前页面无提取结果")
        if self.bundle is not None:
            self.wave_plot.plot_waveforms(self.bundle, self.profile, self.result)
        if page.active_metric is not None and self.result is not None:
            self._on_value_clicked(*page.active_metric)
        else:
            self.result_table._active_metric = None
            self.result_table.table.clearSelection()
            self.wave_plot.disable_interactive_cursors()
        self._active_slope_param = deepcopy(page.active_slope_param)
        self.wave_plot.restore_report_display_state(page.display_state)

    def _start_report_capture_sequence(
        self,
        tempdir: tempfile.TemporaryDirectory,
        results: list[ExtractResult],
        *,
        request_id: int | None = None,
        temperature_code: str | None = None,
        temperature_labels: dict[str, str] | None = None,
        phase_code: str | None = None,
        report_conditions: ReportConditions | None = None,
        image_result_index: int | None = None,
        capture_bundle: WaveformBundle | None = None,
        capture_profile: BridgeProfile | None = None,
        capture_cfg: AppConfig | None = None,
        capture_result: ExtractResult | None = None,
        capture_slope_ranges: dict[str, SlopeRange] | None = None,
        capture_manual_state: dict[str, object] | None = None,
        capture_active_metric: tuple[str, str] | None = None,
        capture_active_slope_param: tuple[str, str] | None = None,
        capture_display_state: dict[str, object] | None = None,
        capture_active_state_frozen: bool = False,
    ) -> None:
        preferred_result = capture_result if capture_result is not None else self.result
        if preferred_result is None or not results:
            _safe_cleanup_tempdir(tempdir)
            self._finish_report_progress("写入失败", ok=False)
            self._release_report_operation()
            return
        if not self._report_progress_active:
            self._begin_report_progress(REPORT_PROGRESS_TOTAL, "准备报告截图...")
        capture_start = max(
            REPORT_PROGRESS_PREPARE_DONE,
            min(self.report_progress.value(), REPORT_PROGRESS_CAPTURE_DONE),
        )
        vb = self.wave_plot.plot.getPlotItem().getViewBox()
        old_x, old_y = vb.viewRange()
        if request_id is None:
            self._report_request_id += 1
            request_id = self._report_request_id
        resolved_image_index = (
            int(image_result_index)
            if image_result_index is not None
            else _report_image_result_index(results, preferred_result)
        )
        resolved_image_index = max(0, min(resolved_image_index, len(results) - 1))
        # Keep Excel data and every screenshot tied to the same immutable
        # selected-page result.  Capture callbacks operate on another copy and
        # therefore cannot feed a default/recalculated value back into the rows
        # that will be written.
        frozen_results = deepcopy(results)
        frozen_results[resolved_image_index] = deepcopy(preferred_result)
        capture_page = _ReportPageState(
            bundle=(
                capture_bundle
                if capture_bundle is not None
                else _snapshot_waveform_bundle(self.bundle)
            ),
            profile=capture_profile if capture_profile is not None else self.profile,
            cfg=deepcopy(capture_cfg if capture_cfg is not None else self.cfg),
            result=deepcopy(preferred_result),
            slope_ranges=deepcopy(
                capture_slope_ranges
                if capture_slope_ranges is not None
                else self._slope_ranges
            ),
            manual_state=deepcopy(
                capture_manual_state
                if capture_manual_state is not None
                else self._snapshot_report_manual_state()
            ),
            active_metric=deepcopy(
                capture_active_metric
                if capture_active_state_frozen
                else self.result_table._active_metric
            ),
            active_slope_param=deepcopy(
                capture_active_slope_param
                if capture_active_state_frozen
                else self._active_slope_param
            ),
            display_state=deepcopy(
                capture_display_state
                if capture_display_state is not None
                else self.wave_plot.snapshot_report_display_state()
            ),
        )
        self._report_capture_state = _ReportCaptureState(
            request_id=request_id,
            tempdir=tempdir,
            directory=Path(tempdir.name),
            params=(),
            results=frozen_results,
            old_x=[float(old_x[0]), float(old_x[1])],
            old_y=[float(old_y[0]), float(old_y[1])],
            capture_start=capture_start,
            capture_span=max(1, REPORT_PROGRESS_CAPTURE_DONE - capture_start),
            capture_size=self._report_plot_capture_size(),
            temperature_code=(
                temperature_code
                if temperature_code in TEMP_CONDITION_DEFAULTS
                else self._current_temperature_code()
            ),
            temperature_labels=dict(
                temperature_labels
                if temperature_labels is not None
                else self._temperature_display_labels()
            ),
            phase_code=(
                str(phase_code).strip().upper()
                if phase_code is not None
                else self._current_report_phase_code()
            ),
            report_conditions=deepcopy(
                report_conditions
                if report_conditions is not None
                else ShortReportConditions()
                if preferred_result.short_circuit_mode
                else DptReportConditions()
            ),
            image_result_index=resolved_image_index,
            capture_page=capture_page,
            restore_page=self._current_report_page_state(),
            images={},
        )
        state = self._report_capture_state
        # Applying the capture page can partially mutate widgets before it
        # raises.  Mark restoration as required before the first mutation so
        # both the page snapshot and the caller's exact ViewBox are recoverable.
        state.snapshot_active = True
        try:
            self._apply_report_page_state(state.capture_page)
            state.params = self._report_image_params()
        except Exception:
            self._report_capture_state = None
            try:
                self._restore_report_capture_view(state)
            except Exception:
                # Cleanup must not replace the original capture-initialization
                # exception with a secondary restoration failure.
                pass
            finally:
                _safe_cleanup_tempdir(state.tempdir)
            raise
        self._set_report_progress(
            capture_start,
            REPORT_PROGRESS_TOTAL,
            "准备报告截图...",
            eta_phase="report-capture",
            eta_completed=0,
            eta_total=len(state.params),
            timing_stage="capture",
            timing_completed=0,
            timing_total=len(state.params),
        )
        self.wave_plot._fit_full_range()
        QTimer.singleShot(0, self._capture_next_report_image)

    def _restore_report_capture_view(self, state: _ReportCaptureState) -> None:
        if state.snapshot_active:
            self._apply_report_page_state(state.restore_page)
            state.snapshot_active = False
        vb = self.wave_plot.plot.getPlotItem().getViewBox()
        vb.setRange(
            xRange=(state.old_x[0], state.old_x[1]),
            yRange=(state.old_y[0], state.old_y[1]),
            padding=0.0,
        )
        self.wave_plot._settle_report_view_layout()

    def _start_report_write_after_capture(
        self,
        state: _ReportCaptureState,
    ) -> None:
        """Start Excel work after restored widget geometry reaches the event loop."""

        if state.request_id != self._report_request_id:
            _safe_cleanup_tempdir(state.tempdir)
            return
        try:
            self._start_report_write_task(
                state.tempdir,
                state.images or {},
                state.results,
                request_id=state.request_id,
                temperature_code=state.temperature_code,
                temperature_labels=state.temperature_labels,
                phase_code=state.phase_code,
                report_conditions=state.report_conditions,
                image_result_index=state.image_result_index,
                slope_header_labels=_report_slope_header_labels(
                    state.capture_page.slope_ranges
                ),
            )
        except Exception as exc:
            self._fail_report_capture(state, exc)

    def _fail_report_capture(
        self,
        state: _ReportCaptureState,
        exc: Exception,
    ) -> None:
        self._report_capture_state = None
        try:
            self._restore_report_capture_view(state)
        except Exception:
            pass
        _safe_cleanup_tempdir(state.tempdir)
        self._finish_report_progress("写入失败", ok=False)
        self._release_report_operation()
        self._alert("critical", "写入报告失败", str(exc))
        self._notify_api_report(ok=False, error=str(exc))

    def _capture_next_report_image(self) -> None:
        state = self._report_capture_state
        if state is None:
            return
        if state.request_id != self._report_request_id:
            self._report_capture_state = None
            try:
                self._restore_report_capture_view(state)
            except Exception:
                pass
            _safe_cleanup_tempdir(state.tempdir)
            return
        try:
            total = len(state.params)
            if state.index >= total:
                self._restore_report_capture_view(state)
                self._set_report_progress(
                    REPORT_PROGRESS_CAPTURE_DONE,
                    REPORT_PROGRESS_TOTAL,
                    "截图完成，准备写入 Excel...",
                )
                self._report_capture_state = None
                # Leave one event-loop boundary between hiding the temporary
                # overview widgets and starting the Excel worker.  This lets
                # Windows/Qt commit the restored high-DPI layout instead of
                # exposing the now-unpainted 86px + 20px reserved area.
                QTimer.singleShot(
                    0,
                    lambda state=state: self._start_report_write_after_capture(state),
                )
                return

            section, name = state.params[state.index]
            if (section, name) == DPT_OVERVIEW_IMAGE_PARAM:
                self.wave_plot._fit_full_range()
            elif self.result is not None and self.result.short_circuit_mode:
                self.wave_plot._fit_full_range()
                self._on_value_clicked(section, name)
                self.wave_plot._fit_full_range()
            else:
                self._on_value_clicked(section, name)
            local_views = state.capture_page.manual_state.get(
                "_parameter_local_views",
                {},
            )
            if isinstance(local_views, dict):
                owned_window = local_views.get((section, name))
                if (
                    isinstance(owned_window, (tuple, list))
                    and len(owned_window) == 2
                ):
                    self.wave_plot.restore_local_x_window_us(
                        (float(owned_window[0]), float(owned_window[1]))
                    )
            # 让本次参数点击/缩放先完整经过一次事件循环，再抓取像素；避免
            # 选中图片后需要轻微移动才能恢复的陈旧帧，也避免嵌套 processEvents 重入。
            QTimer.singleShot(0, self._save_current_report_image)
        except Exception as exc:
            self._fail_report_capture(state, exc)

    def _save_current_report_image(self) -> None:
        state = self._report_capture_state
        if state is None:
            return
        if state.request_id != self._report_request_id:
            self._report_capture_state = None
            try:
                self._restore_report_capture_view(state)
            except Exception:
                pass
            _safe_cleanup_tempdir(state.tempdir)
            return
        try:
            total = len(state.params)
            if state.index >= total:
                QTimer.singleShot(0, self._capture_next_report_image)
                return
            section, name = state.params[state.index]
            display_index = state.index + 1
            path = state.directory / self._safe_report_image_name(
                section,
                name,
                display_index,
            )
            self._save_report_plot_capture(path, state.capture_size)
            if state.images is not None:
                state.images[(section, name)] = path
            progress_value = state.capture_start + int(
                round(state.capture_span * display_index / max(1, total))
            )
            self._set_report_progress(
                min(progress_value, REPORT_PROGRESS_CAPTURE_DONE),
                REPORT_PROGRESS_TOTAL,
                f"截图 {display_index}/{total} · {name}",
                eta_phase="report-capture",
                eta_completed=display_index,
                eta_total=total,
                timing_stage="capture",
                timing_completed=display_index,
                timing_total=total,
            )
            state.index = display_index
            QTimer.singleShot(0, self._capture_next_report_image)
        except Exception as exc:
            self._fail_report_capture(state, exc)

    def _short_desat_image_available(self) -> bool:
        if self.result is None or not self.result.short_circuit_mode:
            return False
        if self.result.short_circuit.desat_time is None:
            return False
        return self._short_circuit_desat_channel() is not None

    def _report_image_params(self) -> tuple[tuple[str, str], ...]:
        if self.result is None:
            return ()
        if not self.result.short_circuit_mode:
            return dpt_report_image_params_for_result(self.result)
        return tuple(
            param
            for param in SHORT_REPORT_IMAGE_PARAMS
            if not self.result.is_metric_unavailable(*param)
            and (
                param != ("短路过程", "Desat动作时间")
                or self._short_desat_image_available()
            )
        )

    def _results_for_export_or_report(self) -> list[ExtractResult]:
        if self.result is None:
            return []
        if (
            self.bundle is None
            or self.result.short_circuit_mode
            or self.result.single_pulse_mode
            or self.result.detected_pulse_count <= 2
        ):
            return [self.result]
        return dpt_export_results(self.bundle, self.profile, self.cfg, self.result)

    def _current_report_template_source(self) -> Path | None:
        if self._report_template_source_path is not None:
            return self._report_template_source_path
        return default_report_template_path()

    def _suggest_report_output_path(self) -> Path:
        template = self._current_report_template_source()
        report_name = (
            template.name
            if template is not None and template.suffix.lower() == ".xlsx"
            else "DPT_report.xlsx"
        )
        if self._current_path:
            base_dir = Path(self._current_path).parent
        elif self.result is not None:
            base_dir = default_export_path(self.result).parent
        else:
            base_dir = Path.home()
        suggested = base_dir / report_name
        if template is not None:
            try:
                if suggested.resolve() == template.resolve():
                    suggested = suggested.with_name(f"{suggested.stem}_报告.xlsx")
            except OSError:
                pass
        return suggested

    def _ensure_report_output_file(self) -> bool:
        if self._report_output_path is None:
            if not self._select_report_output_path():
                return False
        if self._report_output_path is None:
            return False

        target = self._report_output_path
        src = self._current_report_template_source()
        if _same_report_path(target, src):
            self._alert(
                "warning",
                "报告位置不可用",
                "项目报告文件不能与报告模板源文件相同，请重新选择报告位置。",
            )
            return False
        if target.exists():
            return True

        if src is None or not src.is_file():
            self._alert(
                "critical",
                "缺少报告模板",
                "已加载的报告模板不存在，请重新加载模板源。\n\n"
                f"模板:\n{src}",
            )
            return False

        try:
            self._initialize_report_timing(
                existing_report=False,
                report_path=target,
            )
            self._begin_report_progress(
                REPORT_PROGRESS_TOTAL,
                "复制模板...",
                timing_stage="copy-template",
            )
            self._set_report_progress_busy(
                "复制模板...",
                timing_stage="copy-template",
            )
            self._report_output_path = copy_report_template(src, target)
            self._set_report_progress(
                REPORT_PROGRESS_TEMPLATE_DONE,
                REPORT_PROGRESS_TOTAL,
                "模板复制完成",
            )
        except PermissionError as exc:
            self._finish_report_progress("写入失败", ok=False)
            self._alert(
                "critical",
                "生成报告失败",
                "无法写入报告文件，请确认目标文件未被 Excel 打开且目录可写。\n\n"
                f"文件:\n{target}\n\n错误:\n{exc}",
            )
            return False
        except Exception as exc:
            self._finish_report_progress("写入失败", ok=False)
            self._alert("critical", "生成报告失败", str(exc))
            return False

        set_report_output_path(self._report_output_path)
        set_last_export_path(self._report_output_path)
        self._update_report_output_tooltip()
        self.statusBar().showMessage(
            f"已从报告模板生成项目报告: {self._report_output_path.name}",
            3500,
        )
        return True

    def _start_report_prepare_task(self) -> None:
        if self.result is None:
            raise RuntimeError("报告任务启动前提取结果已失效")
        self._report_request_id += 1
        request_id = self._report_request_id
        task = _ReportPrepareTask(
            request_id,
            self.bundle,
            self.profile,
            self.cfg,
            self.result,
            temperature_code=self._current_temperature_code(),
            temperature_labels=self._temperature_display_labels(),
            phase_code=self._current_report_phase_code(),
            slope_ranges=self._slope_ranges,
            manual_state=self._snapshot_report_manual_state(),
            active_metric=self.result_table._active_metric,
            active_slope_param=self._active_slope_param,
            display_state=self.wave_plot.snapshot_report_display_state(),
            report_conditions=self._current_report_conditions(),
        )
        result_snapshot = task.current_result
        if self._report_output_path is not None:
            self._initialize_report_timing(
                existing_report=True,
                report_path=self._report_output_path,
            )
        if not self._report_progress_active:
            self._begin_report_progress(
                REPORT_PROGRESS_TOTAL,
                "准备报告文件...",
                timing_stage="prepare",
            )
        prepare_total = 1
        if (
            not result_snapshot.short_circuit_mode
            and not result_snapshot.single_pulse_mode
            and int(result_snapshot.detected_pulse_count or 0) > 2
        ):
            prepare_total = len(
                dpt_export_pulse_pairs(
                    int(result_snapshot.detected_pulse_count),
                    include_pair=(
                        int(result_snapshot.off_pulse_index),
                        int(result_snapshot.on_pulse_index),
                    ),
                )
            )
        self._set_report_progress(
            REPORT_PROGRESS_TEMPLATE_DONE,
            REPORT_PROGRESS_TOTAL,
            "报告文件已就绪，准备分析数据...",
            eta_phase="report-prepare",
            eta_completed=0,
            eta_total=prepare_total,
            timing_stage="prepare",
            timing_completed=0,
            timing_total=prepare_total,
        )
        task.signals.progress.connect(self._on_report_prepare_progress)
        task.signals.finished.connect(self._on_report_prepare_finished)
        task.signals.failed.connect(self._on_report_prepare_failed)
        self._report_prepare_tasks[request_id] = task
        try:
            self._load_pool.start(task)
        except Exception:
            self._report_prepare_tasks.pop(request_id, None)
            raise

    def _on_report_prepare_progress(
        self,
        request_id: int,
        done: int,
        total: int,
        label: str,
    ) -> None:
        if request_id != self._report_request_id:
            return
        total = max(1, int(total))
        ratio = max(0.0, min(float(done) / total, 1.0))
        span = REPORT_PROGRESS_PREPARE_DONE - REPORT_PROGRESS_TEMPLATE_DONE
        value = REPORT_PROGRESS_TEMPLATE_DONE + int(round(span * ratio))
        self._set_report_progress(
            min(value, REPORT_PROGRESS_PREPARE_DONE),
            REPORT_PROGRESS_TOTAL,
            label,
            eta_phase="report-prepare",
            eta_completed=max(0, int(done)),
            eta_total=total,
            timing_stage="prepare",
            timing_completed=max(0, int(done)),
            timing_total=total,
        )

    def _on_report_prepare_finished(
        self,
        request_id: int,
        results: list[ExtractResult],
    ) -> None:
        task = self._report_prepare_tasks.pop(request_id, None)
        if request_id != self._report_request_id:
            return
        if task is None:
            # A normal GUI report request is only valid together with the
            # frozen page snapshot created at submission time.  Falling back
            # to the current live controls here could silently write a later
            # temperature/phase selection into an earlier report request.
            self._on_report_prepare_failed(
                request_id,
                "报告页面快照已失效，请重新点击“写入报告”后重试。",
            )
            return
        self._set_report_progress(
            REPORT_PROGRESS_PREPARE_DONE,
            REPORT_PROGRESS_TOTAL,
            "报告数据准备完成，准备截图...",
            timing_stage="capture",
        )
        tempdir: tempfile.TemporaryDirectory | None = None
        try:
            tempdir = tempfile.TemporaryDirectory()
            self._start_report_capture_sequence(
                tempdir,
                results,
                request_id=request_id,
                temperature_code=(
                    task.temperature_code if task is not None else None
                ),
                temperature_labels=(
                    task.temperature_labels if task is not None else None
                ),
                phase_code=(task.phase_code if task is not None else None),
                report_conditions=(
                    task.report_conditions if task is not None else None
                ),
                image_result_index=(
                    _report_image_result_index(results, task.current_result)
                    if task is not None
                    else None
                ),
                capture_bundle=(task.bundle if task is not None else None),
                capture_profile=(task.profile if task is not None else None),
                capture_cfg=(task.cfg if task is not None else None),
                capture_result=(task.current_result if task is not None else None),
                capture_slope_ranges=(
                    task.slope_ranges if task is not None else None
                ),
                capture_manual_state=(
                    task.manual_state if task is not None else None
                ),
                capture_active_metric=(
                    task.active_metric if task is not None else None
                ),
                capture_active_slope_param=(
                    task.active_slope_param if task is not None else None
                ),
                capture_display_state=(
                    task.display_state if task is not None else None
                ),
                capture_active_state_frozen=task is not None,
            )
            tempdir = None
        except Exception as exc:
            _safe_cleanup_tempdir(tempdir)
            self._finish_report_progress("写入失败", ok=False)
            self._release_report_operation()
            self._alert("critical", "写入报告失败", str(exc))
            self._notify_api_report(ok=False, error=str(exc))

    def _on_report_prepare_failed(self, request_id: int, message: str) -> None:
        self._report_prepare_tasks.pop(request_id, None)
        if request_id != self._report_request_id:
            return
        self._finish_report_progress("写入失败", ok=False)
        self._release_report_operation()
        self._alert("critical", "写入报告失败", message)
        self._notify_api_report(ok=False, error=message)

    def _write_report_template(self) -> None:
        if not self._try_begin_report_operation():
            # 已有报告在跑：立刻把本次请求判失败，避免 API 侧无限等待。
            self._notify_api_report(ok=False, error="已有报告写入正在进行")
            return
        if self.result is None:
            self._release_report_operation()
            self._alert("warning", "提示", "无提取结果可写入报告")
            self._notify_api_report(ok=False, error="无提取结果可写入报告")
            return
        try:
            self._commit_report_submission_state()
            if not self._ensure_report_output_file():
                self._release_report_operation()
                self._notify_api_report(
                    ok=False,
                    error="报告输出路径或模板不可用",
                )
                return
            self._start_report_prepare_task()
        except PermissionError as e:
            self._finish_report_progress("写入失败", ok=False)
            self._release_report_operation()
            message = (
                "无法保存报告文件，通常是这个 .xlsx 正在被 Excel 打开或没有写入权限。\n"
                "请先关闭该报告文件，再点击“写入报告”。\n\n"
                f"文件:\n{self._report_output_path}\n\n"
                f"错误:\n{e}"
            )
            self._alert("critical", "写入报告失败", message)
            self._notify_api_report(ok=False, error=message)
        except Exception as e:
            self._finish_report_progress("写入失败", ok=False)
            self._release_report_operation()
            self._alert("critical", "写入报告失败", str(e))
            self._notify_api_report(ok=False, error=str(e))

    def _start_report_write_task(
        self,
        tempdir: tempfile.TemporaryDirectory,
        images: dict[tuple[str, str], Path],
        results: list[ExtractResult],
        *,
        request_id: int | None = None,
        temperature_code: str | None = None,
        temperature_labels: dict[str, str] | None = None,
        phase_code: str | None = None,
        report_conditions: ReportConditions | None = None,
        image_result_index: int | None = None,
        sheet_prefix: str | None = None,
        slope_header_labels: dict[str, str] | None = None,
    ) -> None:
        if not results or self._report_output_path is None:
            _safe_cleanup_tempdir(tempdir)
            self._finish_report_progress("写入失败", ok=False)
            self._release_report_operation()
            return
        if sheet_prefix is None:
            # Double-motor projects keep several data folders (``10A2``,
            # ``10B2``) under one report root; the folder name keeps their
            # sheets apart.  Only an already loaded template source may act as
            # the anchor: the default template fallback lives in the repo and
            # would misread shipped sample paths.
            sheet_prefix = report_sheet_prefix_for_paths(
                results[0].source_path,
                report_path=self._report_output_path,
                template_path=self._report_template_source_path,
            )
        if request_id is None:
            self._report_request_id += 1
            request_id = self._report_request_id
        task = _ReportWriteTask(
            request_id,
            results if len(results) > 1 else results[0],
            self._report_output_path,
            images,
            tempdir,
            self._report_target_screen_width_px(),
            (
                temperature_labels
                if temperature_labels is not None
                else self._temperature_display_labels()
            ),
            (
                temperature_code
                if temperature_code in TEMP_CONDITION_DEFAULTS
                else self._current_temperature_code()
            ),
            (
                str(phase_code).strip().upper()
                if phase_code is not None
                else self._current_report_phase_code()
            ),
            (
                int(image_result_index)
                if image_result_index is not None
                else _report_image_result_index(results, self.result or results[0])
            ),
            (
                report_conditions
                if report_conditions is not None
                else ShortReportConditions()
                if results[0].short_circuit_mode
                else DptReportConditions()
            ),
            sheet_prefix=sheet_prefix,
            slope_header_labels=slope_header_labels,
        )
        task.signals.progress.connect(self._on_report_write_progress)
        task.signals.finished.connect(self._on_report_write_finished)
        task.signals.failed.connect(self._on_report_write_failed)
        self._report_tasks[request_id] = task
        self._set_report_busy(True)
        self._set_report_progress_busy(
            "正在打开并写入 Excel...",
            timing_stage="open-workbook",
        )
        try:
            self._load_pool.start(task)
        except Exception:
            self._report_tasks.pop(request_id, None)
            _safe_cleanup_tempdir(tempdir)
            raise

    def _on_report_write_progress(
        self,
        request_id: int,
        value: int,
        total: int,
        label: str,
    ) -> None:
        if request_id != self._report_request_id:
            return
        total = max(1, int(total))
        if label == "保存报告文件":
            self._set_report_progress_busy(
                label,
                value=REPORT_PROGRESS_WRITE_DONE_CAP,
                total=REPORT_PROGRESS_TOTAL,
                timing_stage="save-workbook",
            )
            return
        if label == "整理报告版式":
            self._set_report_progress(
                REPORT_PROGRESS_WRITE_IMAGES_DONE,
                REPORT_PROGRESS_TOTAL,
                label,
                timing_stage="finalize-workbook",
            )
            return
        if label == "插入报告图片":
            done_i = max(0, min(int(value), total))
            ratio = max(0.0, min(float(done_i) / total, 1.0))
            span = REPORT_PROGRESS_WRITE_IMAGES_DONE - REPORT_PROGRESS_WRITE_DATA_DONE
            progress_value = REPORT_PROGRESS_WRITE_DATA_DONE + int(round(span * ratio))
            detail_label = (
                f"插入图片 {done_i}/{total}" if total > 0 else label
            )
            self._set_report_progress(
                min(progress_value, REPORT_PROGRESS_WRITE_IMAGES_DONE),
                REPORT_PROGRESS_TOTAL,
                detail_label,
                eta_phase="report-write-images",
                eta_completed=done_i,
                eta_total=total,
                timing_stage="write-images",
                timing_completed=done_i,
                timing_total=total,
            )
            return
        checkpoint_values = {
            "打开报告文件": REPORT_PROGRESS_WRITE_START,
            "读取报告模板": REPORT_PROGRESS_WRITE_TEMPLATE_DONE,
            "写入报告数据": REPORT_PROGRESS_WRITE_DATA_DONE,
        }
        progress_value = checkpoint_values.get(label, self.report_progress.value())
        expected_images = (
            len(self._report_image_params()) if label == "写入报告数据" else 0
        )
        self._set_report_progress(
            min(progress_value, REPORT_PROGRESS_WRITE_DATA_DONE),
            REPORT_PROGRESS_TOTAL,
            label,
            timing_stage=(
                "open-workbook"
                if label == "打开报告文件"
                else "write-data"
                if label == "读取报告模板"
                else "write-images"
                if label == "写入报告数据"
                else None
            ),
            timing_completed=0,
            timing_total=expected_images,
        )

    def _on_report_write_finished(
        self,
        request_id: int,
        summary: ReportWriteSummary,
        elapsed_ms: float,
    ) -> None:
        task = self._report_tasks.pop(request_id, None)
        if request_id != self._report_request_id or task is None:
            return
        self._finish_report_progress("写入完成 100%", ok=True)
        self._release_report_operation()
        # Publish the durable, concise terminal state before settings I/O and
        # before the modal success dialog disables the parent window.  Updating
        # the QLabel synchronously avoids leaving the last painted
        # ``正在处理报告...`` frame visible behind that dialog.
        terminal_status = f"报告写入完成: {summary.report_path.name}"
        self.statusBar().showMessage(terminal_status)
        self.lbl_top_status.repaint()
        if self._report_output_path is not None:
            set_report_output_path(self._report_output_path)
            set_last_export_path(self._report_output_path)
        self._update_report_output_tooltip()
        terminal_detail = (
            f"已写入报告: {summary.report_path.name} | "
            f"{summary.data_sheet} 第 {summary.data_row}"
            f"{'' if summary.data_rows_written == 1 else f'-{summary.data_row_end}'} 行 | "
            f"图片 {summary.images_written} 张 | 保存 {elapsed_ms:.0f} ms"
        )
        self.lbl_top_status.setToolTip(terminal_detail)
        row_text = (
            f"{summary.data_row} 行"
            if summary.data_rows_written == 1
            else f"{summary.data_row}-{summary.data_row_end} 行（{summary.data_rows_written} 行）"
        )
        self._alert(
            "info",
            "写入成功",
            f"已写入:\n{summary.report_path}\n\n"
            f"数据位置: {summary.data_sheet} 第 {row_text}\n"
            f"图片: {summary.images_written} 张",
        )
        self._notify_api_report(
            ok=True,
            result={
                "report_path": str(summary.report_path),
                "data_sheet": summary.data_sheet,
                "data_row": int(summary.data_row),
                "data_rows_written": int(summary.data_rows_written),
                # 短路报告是单行结果，ReportWriteSummary 不携带 data_row_end；
                # 无条件 int() 会在 _notify_api_report 之前抛 TypeError，
                # 让 API 侧永远收不到真实回执并误判为写错 sheet。回退 data_row。
                "data_row_end": (
                    int(summary.data_row_end)
                    if summary.data_row_end is not None
                    else int(summary.data_row)
                ),
                "images_written": int(summary.images_written),
                "elapsed_ms": float(elapsed_ms),
            },
        )

    def _on_report_write_failed(self, request_id: int, message: str) -> None:
        task = self._report_tasks.pop(request_id, None)
        if request_id != self._report_request_id or task is None:
            return
        self._finish_report_progress("写入失败", ok=False)
        self._release_report_operation()
        report_name = (
            self._report_output_path.name
            if self._report_output_path is not None
            else "当前报告"
        )
        terminal_status = f"报告写入失败: {report_name}"
        self.statusBar().showMessage(terminal_status)
        self.lbl_top_status.setToolTip(f"{terminal_status}\n{message}")
        self.lbl_top_status.repaint()
        self._alert("critical", "写入报告失败", message)
        self._notify_api_report(ok=False, error=message)

    def _export_excel(self) -> None:
        if self.result is None:
            QMessageBox.warning(self, "提示", "无提取结果可导出")
            return
        if self._current_path:
            suggested = Path(self._current_path).with_suffix(".xlsx")
        else:
            suggested = default_export_path(self.result)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 Excel",
            save_dialog_initial_path(suggested),
            "Excel (*.xlsx)",
        )
        if not path:
            return
        if not str(path).lower().endswith(".xlsx"):
            path = str(Path(path).with_suffix(".xlsx"))
        try:
            rows = self._results_for_export_or_report()
            export_to_excel(rows if len(rows) > 1 else rows[0], path)
            set_last_export_path(path)
            suffix = "" if len(rows) == 1 else f"\n\n数据行数: {len(rows)}"
            QMessageBox.information(self, "导出成功", f"已保存:\n{path}{suffix}")
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))
    # ---------------------------------------------------------- API 自动化入口

    def _abandon_api_report(self, waiter: Any) -> None:
        """超时放弃 Only 清理仍属于该 waiter 的占位

        GUI 侧流水线可能还在跑 截图或写 Excel 不能强行中断
        否则半截图状态会污染下一次请求 这里只释放当前有活跃 API 报告
        这一凭证 迟到的终态由 _notify_api_report 的守卫丢弃
        """
        if self._api_report_waiter is not waiter:
            return
        self._api_report_waiter = None
        if self._api_silent > 0:
            self._api_silent -= 1

    def _notify_api_report(
        self,
        *,
        ok: bool,
        result: dict[str, Any] | None = None,
        error: str = "",
        detail: str = "",
    ) -> None:
        """把报告流水线终态回传给在 API 线程阻塞等待的调用方。"""
        waiter = self._api_report_waiter
        if waiter is None:
            # 已被 _abandon_api_report 超时释放 静默计数也已归位
            # 迟到的终态直接丢弃 不能再减一次 silent
            return
        self._api_report_waiter = None
        if self._api_silent > 0:
            self._api_silent -= 1
        waiter.finish(ok=ok, result=result, error=error, detail=detail)

    def api_set_report_paths(
        self, *, template: str | None = None, output: str | None = None
    ) -> dict[str, Any]:
        """直接设置报告模板源与输出路径，跳过两个文件对话框。"""
        if template:
            self._report_template_source_path = Path(template).expanduser()
            set_report_template_source_path(self._report_template_source_path)
            self._update_report_template_tooltip()
        if output:
            target = Path(output).expanduser()
            if target.suffix.lower() != ".xlsx":
                target = target.with_suffix(".xlsx")
            self._report_output_path = target
            set_report_output_path(target)
            set_last_export_path(target)
            self._update_report_output_tooltip()
        template_path = self._report_template_source_path
        output_path = self._report_output_path
        return {
            "template": str(template_path) if template_path else None,
            "output": str(output_path) if output_path else None,
            "template_exists": bool(template_path and template_path.is_file()),
            "output_exists": bool(output_path and output_path.is_file()),
        }

    def api_load_file(
        self,
        path: str,
        *,
        test_mode: str | None = None,
        phase: str | None = None,
        bridge: str | None = None,
    ) -> dict[str, Any]:
        """同步加载波形并立即绘制，返回提取摘要。异常原样抛给调用方。

        ``phase``/``bridge`` 只是**希望值**：加载成功后相别/桥臂仍以文件路径与
        接线推断为权威（``_apply_loaded_waveform`` → ``_set_profile_combos(guessed)``），
        推断结果覆盖了显式入参时不会报错，只会在返回体的 ``selection_honored``
        里诚实标出 ``False``。调用方必须看这个字段，不要假设入参生效。

        正因为「先改下拉框、再加载」而推断可能覆盖，``api_load_file`` 自己负责
        记录旧选择 → 应用 → 加载 → **失败回滚**。失败后若留下
        ``combo_bridge=请求桥臂`` 而 ``_temperature_context`` 仍是旧桥臂的脱节
        状态，随后 ``gui_write_report`` 就会把旧桥臂的温度写进新桥臂的行
        （A列=UL / B列=175℃，而 lower 的 HT 实际是 150）。

        切相别/桥臂/测试模式全程屏蔽信号、**不预先重算**：新模式的结果由加载
        本身给出；失败回滚同时还原 profile，使失败后 profile 与回滚后的
        桥臂/模式一致（bundle/result 在加载早期失败时未被替换，无需还原）。
        """
        old_phase_index = self.combo_phase.currentIndex()
        old_bridge_index = self.combo_bridge.currentIndex()
        old_mode = str(self.cfg.test_mode.mode)
        old_profile = self.profile
        self._apply_api_profile_selection(phase, bridge)
        try:
            if test_mode:
                mode = parse_test_mode(test_mode)
                if str(self.cfg.test_mode.mode) != mode.value:
                    # 只切模式，**不**触发重算：_on_test_mode_changed 会立刻
                    # _recalculate，在加载成功之前就把旧波形按新模式重算一遍；
                    # 一旦随后加载失败、回滚把模式拉回旧值，就留下
                    # 「模式=dpt / 结果=short」这种混合态，写报告直接失败。
                    # 这里复刻 _on_test_mode_changed 其余两步（UI + profile），
                    # 真正的新模式结果由下面的 _load_file 提取给出。
                    idx = self.combo_test_mode.findData(mode.value)
                    if idx >= 0:
                        self.combo_test_mode.blockSignals(True)
                        try:
                            self.combo_test_mode.setCurrentIndex(idx)
                        finally:
                            self.combo_test_mode.blockSignals(False)
                    self.cfg.test_mode.mode = mode.value
                    self._apply_test_mode_ui()
                    self.profile = self._current_profile()
            restore_silent = self._api_silent
            self._api_silent += 1
            try:
                self._load_file(path, raise_on_error=True)
            finally:
                self._api_silent = restore_silent
        except BaseException:
            self._rollback_api_profile_selection(
                old_phase_index, old_bridge_index, old_mode
            )
            # bundle/result 无需还原：_load_file 先在纯函数里解析、成功后才
            # _apply_loaded_waveform，早期失败时它们从未被替换。只需把 profile
            # 拉回，使失败后 profile 与回滚后的桥臂/模式一致。
            self.profile = old_profile
            raise
        result = self.result
        bundle = self.bundle
        requested_phase = str(phase).strip().upper() if phase else None
        requested_bridge = str(bridge).strip().lower() if bridge else None
        applied_phase = str(self.combo_phase.currentData() or "U").strip().upper()
        applied_bridge = str(self.combo_bridge.currentData() or "upper").strip().lower()
        selection_honored: bool | None = None
        if requested_phase is not None or requested_bridge is not None:
            selection_honored = (
                requested_phase in (None, applied_phase)
                and requested_bridge in (None, applied_bridge)
            )
        return {
            "path": path,
            "test_mode": parse_test_mode(self.cfg.test_mode.mode).value,
            "has_result": result is not None,
            "short_circuit_mode": bool(result.short_circuit_mode) if result else False,
            "single_pulse_mode": bool(result.single_pulse_mode) if result else False,
            "detected_pulse_count": int(result.detected_pulse_count) if result else 0,
            "off_pulse_index": int(result.off_pulse_index) if result else 0,
            "on_pulse_index": int(result.on_pulse_index) if result else 0,
            "channels": sorted(bundle.channels.keys()) if bundle else [],
            "status": self.statusBar().currentMessage(),
            # 显式入参只是希望值：applied_* 才是真正生效的下拉值。
            "requested_phase": requested_phase,
            "requested_bridge": requested_bridge,
            "applied_phase": applied_phase,
            "applied_bridge": applied_bridge,
            # 未传参数时为 None；请求了但被路径/接线推断覆盖时为 False。
            "selection_honored": selection_honored,
        }

    def _apply_api_profile_selection(
        self, phase: str | None, bridge: str | None
    ) -> None:
        """把相别/桥臂写进下拉框。屏蔽信号，避免触发一次无用的全量重算。"""
        for combo, value in (
            (self.combo_phase, phase),
            (self.combo_bridge, bridge),
        ):
            if not value:
                continue
            index = combo.findData(str(value))
            if index < 0:
                index = combo.findData(str(value).lower())
            if index < 0 or index == combo.currentIndex():
                continue
            combo.blockSignals(True)
            try:
                combo.setCurrentIndex(index)
            finally:
                combo.blockSignals(False)

    def _rollback_api_profile_selection(
        self, phase_index: int, bridge_index: int, mode: str
    ) -> None:
        """把相别/桥臂/测试模式恢复到 ``api_load_file`` 调用前，并让上下文跟随。

        下拉框同样屏蔽信号复位（不触发重算、不弹提示），复位后再显式调用
        ``_switch_temperature_context`` / ``_switch_report_condition_context``：
        两者都只在目标上下文与当前不一致时才换一组值，所以重复调用不会产生
        多余的落盘或控件抖动。异常由调用方原样抛给协议层。
        """
        for combo, index in (
            (self.combo_phase, phase_index),
            (self.combo_bridge, bridge_index),
        ):
            if index < 0 or index == combo.currentIndex():
                continue
            combo.blockSignals(True)
            try:
                combo.setCurrentIndex(index)
            finally:
                combo.blockSignals(False)
        if str(self.cfg.test_mode.mode) != str(mode):
            self.cfg.test_mode.mode = str(mode)
            index = self.combo_test_mode.findData(str(mode))
            if index >= 0 and index != self.combo_test_mode.currentIndex():
                self.combo_test_mode.blockSignals(True)
                try:
                    self.combo_test_mode.setCurrentIndex(index)
                finally:
                    self.combo_test_mode.blockSignals(False)
            self._apply_test_mode_ui()
        # 顺序要紧：_switch_* 都从下拉框现读桥臂，必须先把下拉框恢复回去。
        self._switch_temperature_context()
        self._switch_report_condition_context()

    def _report_result_mode_matches(self) -> bool | None:
        """当前测试模式推断出的报告口径与已有结果的实际类型是否一致。

        报告 writer 在两者不一致时会直接抛 ``TypeError``（模板按模式选 sheet
        与字段），协议调用方需要提前看得见这个坑，而不是等写报告时才炸。
        无结果时返回 ``None``：没有可写的东西，也就无从比较。
        """
        if self.result is None:
            return None
        return (self._report_condition_mode_key() == "short") == bool(
            self.result.short_circuit_mode
        )

    def api_set_temperature(
        self, code: str, value: float | None = None
    ) -> dict[str, Any]:
        """设置温度工况与温度值，等价于「下拉选 code + ℃ 框填 value」。

        严格按界面同源顺序执行，不另写一套持久化：
        ``_switch_temperature_context``（对齐桥臂）→ 写 ``_temperature_values``
        与 ``_save_temperature_value``（温度值落盘）→ ``_set_temperature_code``
        （屏蔽信号地同步下拉框与 ℃ 框）→ ``_save_current_setup_selection``
        （``conditions/temperature_code`` 落盘）→ 刷新结果表温度标签。
        省略 ``value`` 时只切工况，该 code 保持自己的既有温度值。
        """
        normalized = str(code or "").strip().upper()
        if normalized not in TEMP_CONDITION_DEFAULTS:
            raise ValueError(
                "invalid_temperature_code: 温度工况码必须是 "
                f"{'/'.join(TEMP_CONDITION_DEFAULTS)} 之一，收到 {code!r}"
            )
        low = float(self.spin_temp_value.minimum())
        high = float(self.spin_temp_value.maximum())
        number = float(value) if value is not None else None
        if number is not None and (
            not math.isfinite(number) or not low <= number <= high
        ):
            raise ValueError(
                "invalid_temperature_value: 温度值必须是 "
                f"{low:g}~{high:g} ℃ 之间的有限数，收到 {value!r}"
            )
        # 相别/桥臂可能刚被 api_load_file 换过（那条路径屏蔽了信号，不会触发
        # _on_phase_bridge_changed），先对齐温度上下文，否则值会被写进上一个
        # 桥臂的键，下次切回来就是界面残留值。
        self._switch_temperature_context()
        if number is not None:
            self._temperature_values[normalized] = number
            self._save_temperature_value(normalized, number)
        # _set_temperature_code 内部屏蔽信号地同步下拉框与 ℃ 框：既不依赖
        # valueChanged 是否发出，也不会顺带触发一次无意义的重算。
        self._set_temperature_code(normalized)
        # 工况码本身必须经 _save_current_setup_selection 落盘
        # （conditions/temperature_code/<bridge>），只写温度值是半个状态：
        # 下次冷启动会挂回旧工况，报告温度身份随之漂移。
        self._save_current_setup_selection()
        self.result_table.set_temperature_labels(self._temperature_display_labels())
        if self.result is not None:
            self.result_table.set_result(self.result)
        return {
            "code": normalized,
            "value": float(self._temperature_values[normalized]),
            "bridge": self._temperature_context,
            "temperatures": {
                item: float(self._temperature_values[item])
                for item in TEMP_CONDITION_DEFAULTS
            },
            "result_mode_matches": self._report_result_mode_matches(),
        }

    def api_set_report_conditions(self, values: dict[str, Any]) -> dict[str, Any]:
        """写入报告工况字段，等价于「在工况输入框输入并触发 editingFinished」。

        只改传入的字段（部分更新），``null`` 表示清空该字段。工况不参与计算，
        因此全程不碰 ``_recalculate``；落盘复用 ``_save_current_report_conditions``。
        """
        if not isinstance(values, dict) or not values:
            raise ValueError("missing_param: 至少给出一个报告工况字段")
        # 字段表跟着 (测试模式, 桥臂) 走，必须先对齐上下文，否则按位置
        # zip 到编辑框会把 A 模式的字段值写进 B 模式的输入框。
        self._switch_report_condition_context()
        mode_key = self._report_condition_mode_key()
        specs = self._report_condition_specs(mode_key)
        allowed = [field for field, _label, _unit in specs]
        unknown = sorted(set(values) - set(allowed))
        if unknown:
            raise ValueError(
                f"mode_mismatch: 当前测试模式为 {mode_key}，可用工况字段："
                f"{', '.join(allowed)}；本次传入的 {', '.join(unknown)} 不属于该模式"
            )
        # 数值域直接取编辑框的 QDoubleValidator：负值在界面上会被
        # numeric_value() 读成 None，放过去等于静默清空报告 C 列。
        upper = 1e9
        if self._report_condition_edits:
            validator = self._report_condition_edits[0].validator()
            if hasattr(validator, "top"):
                upper = float(validator.top())
        normalized: dict[str, float | None] = {}
        for field, raw in values.items():
            if raw is None:
                normalized[field] = None
                continue
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(
                    f"invalid_condition_value: 工况字段 {field} 需要数字或 null，"
                    f"收到 {raw!r}"
                )
            number = float(raw)
            if not math.isfinite(number) or not 0.0 <= number <= upper:
                raise ValueError(
                    f"invalid_condition_value: 工况字段 {field} 必须落在 "
                    f"0~{upper:g}，收到 {raw!r}"
                )
            normalized[field] = number
        for (field, _label, _unit), edit in zip(specs, self._report_condition_edits):
            if field in normalized:
                edit.set_numeric_value(normalized[field])
        self._save_current_report_conditions()
        self._update_report_condition_edit_widths()
        return {
            "mode": mode_key,
            "bridge": str(self.combo_bridge.currentData() or "upper").lower(),
            "conditions": {
                field: edit.numeric_value()
                for (field, _label, _unit), edit in zip(
                    specs, self._report_condition_edits
                )
            },
            "result_mode_matches": self._report_result_mode_matches(),
        }

    def api_get_report_context(self) -> dict[str, Any]:
        """返回当前页面会写进报告的温度与工况口径。

        一律走页面取值器（``_current_report_conditions`` 内部会先对齐工况
        上下文），不读 QSettings 回填：QSettings 只是控件状态的镜像，页面
        保存时还会反过来覆盖它，照它回填会拿到过期口径。
        """
        mode_key = self._report_condition_mode_key()
        conditions = self._current_report_conditions()
        code = self._current_temperature_code()
        template = self._report_template_source_path
        output = self._report_output_path
        return {
            "test_mode": parse_test_mode(self.cfg.test_mode.mode).value,
            "phase": str(self.combo_phase.currentData() or "U").strip().upper(),
            "bridge": str(self.combo_bridge.currentData() or "upper").strip().lower(),
            # 报告抬头用的是由此刻下拉推导的相别码，这里给的就是写进报告的那一个。
            "profile_code": self._current_report_phase_code(),
            "temperature_code": code,
            "temperature_value": float(self._temperature_values[code]),
            "temperatures": {
                item: float(value) for item, value in self._temperature_values.items()
            },
            # 报告里实际写出的温度文本（如 "175℃"），与数字口径同源同刻。
            "temperature_labels": self._temperature_display_labels(),
            "conditions": {
                field: getattr(conditions, field)
                for field, _label, _unit in self._report_condition_specs(mode_key)
            },
            "template": str(template) if template else None,
            "output": str(output) if output else None,
            "result_mode_matches": self._report_result_mode_matches(),
        }

    def api_begin_write_report(self, waiter: Any) -> dict[str, Any]:
        """非阻塞发起写报告；终态通过 ``waiter`` 回传。

        返回 ``started=True`` 表示异步流水线已接管，调用方应转到工作线程
        阻塞等待 ``waiter.done``——绝不能在本方法里等，否则 Qt 事件循环
        被占死，截图用的 ``QTimer.singleShot`` 与 QRunnable 回执都发不出。
        """
        if self._api_report_waiter is not None:
            return {"started": False, "error": "已有 API 报告写入正在进行"}
        if self.result is None:
            return {"started": False, "error": "无提取结果可写入报告"}
        if self._report_output_path is None:
            return {"started": False, "error": "未设置报告输出路径"}
        output_path = self._report_output_path
        self._api_report_waiter = waiter
        self._api_silent += 1
        try:
            self._write_report_template()
        except Exception as exc:  # 同步阶段异常（模板缺失等）
            self._notify_api_report(ok=False, error=str(exc))
            return {"started": False, "error": str(exc)}
        if not self._report_operation_active:
            # 提前 return 说明前置校验失败，流水线根本没起。
            self._notify_api_report(ok=False, error="报告流水线未能启动")
            return {"started": False, "error": "报告流水线未能启动"}
        return {"started": True, "output": str(output_path)}

    def start_api_server(
        self, port: int = 8765, token: str | None = None
    ) -> str | None:
        """启动内嵌 API 服务，返回可访问的 base_url；失败返回 ``None``。

        早期实现把 ``ensure_running`` 吞掉的异常连同 ``None`` 一起返回，
        用户在界面上得不到任何反馈，只能看到「点了没反应」。这里把失败
        显性化：端口占用等原因会写进状态栏，不再静默。
        """
        try:
            from dpt_extractor.api import gui_host
        except Exception as exc:  # pragma: no cover - 可选依赖缺失
            self.statusBar().showMessage(f"API 服务不可用：{exc}", 10000)
            return None
        # 在 Qt 主线程创建派发器并把主窗口登记进桥接器，否则 API 后台
        # 线程拿不到任何可用的 GUI 入口，七个 gui_* 命令会全部失联。
        try:
            self._api_dispatcher = gui_host.create_dispatcher()
            self._api_bridge = _MainWindowApiBridge(self)
            gui_host.register_gui_bridge(
                self._api_bridge, dispatcher=self._api_dispatcher
            )
        except Exception as exc:  # pragma: no cover - 极罕见
            self.statusBar().showMessage(f"GUI 桥接器注册失败：{exc}", 15000)
            return None
        handle = gui_host.ensure_running(port=port, token=token)
        if handle is None:
            reason = gui_host.last_error() or "未知原因"
            self.statusBar().showMessage(f"API 服务启动失败：{reason}", 15000)
            return None
        url = gui_host.current_url()
        active = gui_host.current_token() or ""
        hint = f"{active[:8]}…" if active else "无"
        self.statusBar().showMessage(
            f"API 服务已就绪：{url}（令牌 {hint}）", 15000
        )
        return url

    def stop_api_server(self):
        try:
            from dpt_extractor.api import gui_host
        except Exception:
            return
        gui_host.shutdown()
