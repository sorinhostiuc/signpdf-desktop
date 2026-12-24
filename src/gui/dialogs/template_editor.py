"""
SignPDF — TemplateEditorDialog (extracted from main_window.py).
Full editor for creating / editing a signing template.
Two-tab layout: General (2 columns) + Placement & Rules.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QLineEdit, QFormLayout, QCheckBox, QDoubleSpinBox, QTextEdit,
    QFileDialog, QTabWidget, QWidget, QSlider, QTableWidget,
    QTableWidgetItem, QGridLayout, QSpinBox, QGroupBox,
)
from PySide6.QtCore import Qt

from ...core.config import AppSettings
from ...core.template import SigningTemplate
from ...core.i18n import tr
from ...core.text_variants import format_text_variants, parse_text_variants
from ..design_tokens import get_colors, RADIUS
from ..icons import main_icon
from ..styled_dialogs import styled_warning as _styled_warning


class TemplateEditorDialog(QDialog):
    """Full editor for creating / editing a signing template.
    Two-tab layout: General (2 columns) + Placement & Rules."""

    def __init__(self, parent=None, template: Optional[SigningTemplate] = None,
                 available_stamps: Optional[List[str]] = None):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self.setWindowTitle(
            tr("template_dialog_title") + " \u2014 " + tr("template_edit_btn")
        )
        self.setMinimumWidth(680)
        self.setMinimumHeight(540)
        self._template = template or SigningTemplate()
        self._available_stamps = available_stamps or []

        layout = QVBoxLayout(self)

        # ── Top bar: title + OK/Cancel buttons at top-right ──
        top_bar = QHBoxLayout()
        top_bar.addStretch()
        _btn_ok = QPushButton("\u2714 OK")
        _btn_ok.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 18px; font-weight: 600; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )
        _btn_ok.clicked.connect(self._on_accept)
        top_bar.addWidget(_btn_ok)
        _btn_cancel = QPushButton("Cancel")
        _btn_cancel.setStyleSheet(
            f"QPushButton {{ background-color: {_c['text-secondary']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 14px; font-weight: 500; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {_c['text-tertiary']}; }}"
        )
        _btn_cancel.clicked.connect(self.reject)
        top_bar.addWidget(_btn_cancel)
        layout.addLayout(top_bar)

        # ── Tab widget ──
        self._tabs = QTabWidget()
        layout.addWidget(self._tabs)

        # ═══════════════════════════════════════════════════════════════════
        # TAB 1: General (two-column)
        # ═══════════════════════════════════════════════════════════════════
        tab1 = QWidget()
        tab1_layout = QHBoxLayout(tab1)
        tab1_layout.setSpacing(20)

        # ── Left column ──
        left_form = QFormLayout()
        left_form.setSpacing(8)

        self.name_edit = QLineEdit(self._template.name)
        self.name_edit.setPlaceholderText(tr("template_name_placeholder"))
        left_form.addRow(tr("template_name"), self.name_edit)


        self.stamp_combo = QComboBox()
        self.stamp_combo.addItem("\u2014")
        for s in self._available_stamps:
            self.stamp_combo.addItem(s)
        if self._template.stamp_name:
            idx = self.stamp_combo.findText(self._template.stamp_name)
            if idx >= 0:
                self.stamp_combo.setCurrentIndex(idx)
        left_form.addRow(tr("template_stamp_label"), self.stamp_combo)

        self.desc_edit = QLineEdit(self._template.description)
        self.desc_edit.setPlaceholderText(tr("template_desc_placeholder"))
        left_form.addRow(tr("template_description"), self.desc_edit)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem(main_icon("method-auto"), tr('mode_auto'), "auto")
        self.mode_combo.addItem(main_icon("method-token-physical"), tr('mode_pkcs11'), "pkcs11")
        self.mode_combo.addItem(main_icon("method-software-cert"), tr('mode_p12'), "p12")
        self.mode_combo.addItem(main_icon("method-visual-stamp"), tr('mode_visual'), "visual_only")
        for i in range(self.mode_combo.count()):
            if self.mode_combo.itemData(i) == self._template.signing_mode:
                self.mode_combo.setCurrentIndex(i)
                break
        left_form.addRow(tr("sign_method"), self.mode_combo)

        self.page_combo = QComboBox()
        for val, label in [("all", tr("template_all_pages")),
                           ("first", tr("template_first_page")),
                           ("last", tr("template_last_page")),
                           ("manual", tr("template_manual_page")),
                           ("custom", tr("template_custom_page")),
                           ("text_pages", tr("template_text_pages") if tr("template_text_pages") != "template_text_pages" else "Pages with relevant text"),
                           ("best_match", tr("template_best_match"))]:
            self.page_combo.addItem(label, val)
        for i in range(self.page_combo.count()):
            if self.page_combo.itemData(i) == self._template.page_selection:
                self.page_combo.setCurrentIndex(i)
                break
        left_form.addRow(tr("template_pages_label"), self.page_combo)

        self._page_spin_label = QLabel(tr("template_custom_page_label"))
        self._page_spin = QSpinBox()
        self._page_spin.setRange(1, 999)
        self._page_spin.setValue(getattr(self._template, 'page_number', 0) or 2)
        _is_custom = self._template.page_selection == "custom"
        self._page_spin.setVisible(_is_custom)
        self._page_spin_label.setVisible(_is_custom)
        self.page_combo.currentIndexChanged.connect(lambda: (
            self._page_spin.setVisible(self.page_combo.currentData() == "custom"),
            self._page_spin_label.setVisible(self.page_combo.currentData() == "custom"),
        ))
        left_form.addRow(self._page_spin_label, self._page_spin)
        pages_tip = QLabel(tr("template_pages_search_tip"))
        pages_tip.setStyleSheet(f"font-size: 11px; color: {_c['text-tertiary']};")
        pages_tip.setWordWrap(True)
        left_form.addRow("", pages_tip)

        tab1_layout.addLayout(left_form, 1)

        # ── Right column ──
        right_form = QFormLayout()
        right_form.setSpacing(8)

        # (Logo removed from General tab)
        self._tmpl_logo_path = QLineEdit(self._template.logo_path)
        self._tmpl_logo_path.setVisible(False)

        # Output directory
        out_row = QHBoxLayout()
        self.output_edit = QLineEdit(self._template.output_dir)
        self.output_edit.setPlaceholderText(tr("template_output_placeholder"))
        out_row.addWidget(self.output_edit)
        btn_browse = QPushButton(tr("btn_select"))
        btn_browse.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 4px 12px; font-weight: 500; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        btn_browse.clicked.connect(self._browse_output)
        out_row.addWidget(btn_browse)
        right_form.addRow(tr("template_output_label"), out_row)

        # Scale — slider 10%-300%, default 100%
        scale_row = QHBoxLayout()
        self.scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.scale_slider.setRange(10, 300)
        scale_pct = max(10, min(300, int(self._template.scale * 100)))
        self.scale_slider.setValue(scale_pct)
        self.scale_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.scale_slider.setTickInterval(50)
        self._scale_label = QLabel(f"{scale_pct}%")
        self._scale_label.setMinimumWidth(40)
        self._scale_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.scale_slider.valueChanged.connect(
            lambda v: self._scale_label.setText(f"{v}%")
        )
        scale_row.addWidget(self.scale_slider, 1)
        scale_row.addWidget(self._scale_label)
        right_form.addRow(tr("tmpl_scale_label"), scale_row)

        rotation = getattr(self._template, "rotation", None)
        try:
            rotation_deg = int(rotation) % 360 if rotation is not None else 0
        except (TypeError, ValueError):
            rotation_deg = 0
        rot_row = QHBoxLayout()
        self.rotation_spin = QSpinBox()
        self.rotation_spin.setRange(0, 359)
        self.rotation_spin.setSingleStep(15)
        self.rotation_spin.setSuffix(" deg")
        self.rotation_spin.setValue(rotation_deg)
        btn_left = QPushButton("-15")
        btn_left.setToolTip(tr("rotate_left_tip"))
        btn_left.clicked.connect(
            lambda: self.rotation_spin.setValue((self.rotation_spin.value() - 15) % 360)
        )
        btn_right = QPushButton("+15")
        btn_right.setToolTip(tr("rotate_right_tip"))
        btn_right.clicked.connect(
            lambda: self.rotation_spin.setValue((self.rotation_spin.value() + 15) % 360)
        )
        btn_reset = QPushButton("0")
        btn_reset.setToolTip("Reset rotation")
        btn_reset.clicked.connect(lambda: self.rotation_spin.setValue(0))
        rot_row.addWidget(self.rotation_spin)
        rot_row.addWidget(btn_left)
        rot_row.addWidget(btn_right)
        rot_row.addWidget(btn_reset)
        rot_row.addStretch(1)
        right_form.addRow(tr("preview_rotation_tip"), rot_row)

        self.preview_check = QCheckBox(tr("template_preview_check"))
        self.preview_check.setChecked(self._template.show_preview)
        right_form.addRow("", self.preview_check)

        tab1_layout.addLayout(right_form, 1)
        self._tabs.addTab(tab1, tr("tmpl_tab_general"))

        # ═══════════════════════════════════════════════════════════════════
        # TAB 2: Placement (clean, no GroupBox wrappers)
        # ═══════════════════════════════════════════════════════════════════
        tab2 = QWidget()
        tab2_layout = QVBoxLayout(tab2)
        tab2_layout.setSpacing(8)
        tab2_layout.setContentsMargins(12, 12, 12, 12)

        # Checkbox auto-detect
        self.auto_detect_check = QCheckBox(tr("template_auto_detect_tip"))
        self.auto_detect_check.setChecked(self._template.use_auto_detect)
        self.auto_detect_check.toggled.connect(self._on_placement_toggle)
        tab2_layout.addWidget(self.auto_detect_check)

        # ── Paper format (reference for offset units) ──
        paper_row = QHBoxLayout()
        paper_row.setSpacing(8)
        paper_row.addWidget(QLabel(tr("tmpl_paper_format")))
        self._paper_combo = QComboBox()
        # (name, width_cm, height_cm)
        self._paper_formats = [
            ("A4", 21.0, 29.7),
            ("A3", 29.7, 42.0),
            ("A5", 14.8, 21.0),
            ("Letter", 21.59, 27.94),
            ("Legal", 21.59, 35.56),
        ]
        for name, w, h in self._paper_formats:
            self._paper_combo.addItem(f"{name}  ({w} \u00d7 {h} cm)", name)
        self._paper_combo.setCurrentIndex(0)  # A4 default
        paper_row.addWidget(self._paper_combo)
        paper_row.addStretch()
        tab2_layout.addLayout(paper_row)

        # Offset explanation
        offset_tip = QLabel(tr("tmpl_offset_tip"))
        offset_tip.setStyleSheet(f"font-size: 11px; color: {_c['text-tertiary']};")
        offset_tip.setWordWrap(True)
        tab2_layout.addWidget(offset_tip)

        # ── Auto-detect group ──
        self._auto_detect_group = QWidget()
        ad_layout = QVBoxLayout(self._auto_detect_group)
        ad_layout.setContentsMargins(4, 8, 0, 0)
        ad_layout.setSpacing(8)

        # Position + Offset
        pos_row = QHBoxLayout()
        pos_row.setSpacing(8)
        pos_row.addWidget(QLabel(tr("template_position_label")))
        self.side_combo = QComboBox()
        self.side_combo.setMinimumWidth(100)
        for val, label in [("right", tr("template_side_right")),
                           ("left", tr("template_side_left")),
                           ("top", tr("template_side_top")),
                           ("bottom", tr("template_side_bottom"))]:
            self.side_combo.addItem(label, val)
        for i in range(self.side_combo.count()):
            if self.side_combo.itemData(i) == self._template.auto_detect_side:
                self.side_combo.setCurrentIndex(i)
                break
        pos_row.addWidget(self.side_combo)
        pos_row.addSpacing(8)
        pos_row.addWidget(QLabel("X:"))
        self.ad_offset_x_spin = QDoubleSpinBox()
        self.ad_offset_x_spin.setRange(-7.0, 7.0)
        self.ad_offset_x_spin.setDecimals(2)
        self.ad_offset_x_spin.setSingleStep(0.1)
        self.ad_offset_x_spin.setValue(round(self._template.auto_detect_offset_x / 28.35, 2))
        self.ad_offset_x_spin.setSuffix(" cm")
        self.ad_offset_x_spin.setToolTip("+ \u2192 dreapta, \u2013 \u2192 st\u00e2nga")
        pos_row.addWidget(self.ad_offset_x_spin)
        pos_row.addWidget(QLabel("Y:"))
        self.ad_offset_y_spin = QDoubleSpinBox()
        self.ad_offset_y_spin.setRange(-7.0, 7.0)
        self.ad_offset_y_spin.setDecimals(2)
        self.ad_offset_y_spin.setSingleStep(0.1)
        self.ad_offset_y_spin.setValue(round(self._template.auto_detect_offset_y / 28.35, 2))
        self.ad_offset_y_spin.setSuffix(" cm")
        self.ad_offset_y_spin.setToolTip("+ \u2192 jos, \u2013 \u2192 sus")
        pos_row.addWidget(self.ad_offset_y_spin)
        pos_row.addStretch()
        ad_layout.addLayout(pos_row)

        # Name variants — label + tip above, textarea below
        nv_label = QLabel(tr("tmpl_name_variants_label"))
        nv_label.setStyleSheet("font-weight: 600; font-size: 12px;")
        ad_layout.addWidget(nv_label)
        nv_tip = QLabel(tr("tmpl_name_variants_tip"))
        nv_tip.setStyleSheet(f"font-size: 11px; color: {_c['text-tertiary']};")
        nv_tip.setWordWrap(True)
        ad_layout.addWidget(nv_tip)
        self.name_variants_edit = QTextEdit()
        self.name_variants_edit.setMaximumHeight(80)
        self.name_variants_edit.setPlaceholderText(
            'Popescu Ion\n"Director General\nProf. Popescu Ion"'
        )
        if self._template.name_variants:
            self.name_variants_edit.setPlainText(
                format_text_variants(self._template.name_variants)
            )
        ad_layout.addWidget(self.name_variants_edit)

        match_row = QHBoxLayout()
        match_row.setSpacing(8)
        match_row.addWidget(QLabel(tr("template_text_match_mode_label")))
        self.text_match_mode_combo = QComboBox()
        self.text_match_mode_combo.setMinimumWidth(220)
        for label_key, value in [
            ("template_match_any_full", "any_full"),
            ("template_match_all_full", "all_full"),
            ("template_match_any_partial", "any_partial"),
            ("template_match_all_partial", "all_partial"),
        ]:
            self.text_match_mode_combo.addItem(tr(label_key), value)
        current_match_mode = getattr(self._template, "text_match_mode", "any_full") or "any_full"
        for i in range(self.text_match_mode_combo.count()):
            if self.text_match_mode_combo.itemData(i) == current_match_mode:
                self.text_match_mode_combo.setCurrentIndex(i)
                break
        match_row.addWidget(self.text_match_mode_combo)
        match_row.addStretch()
        ad_layout.addLayout(match_row)
        match_tip = QLabel(tr("template_text_match_mode_tip"))
        match_tip.setStyleSheet(f"font-size: 11px; color: {_c['text-tertiary']};")
        match_tip.setWordWrap(True)
        ad_layout.addWidget(match_tip)

        occurrence_row = QHBoxLayout()
        occurrence_row.setSpacing(8)
        occurrence_row.addWidget(QLabel(tr("template_text_occurrence_mode_label")))
        self.text_occurrence_combo = QComboBox()
        self.text_occurrence_combo.setMinimumWidth(220)
        self.text_occurrence_combo.addItem(tr("template_occurrence_best"), "best")
        self.text_occurrence_combo.addItem(tr("template_occurrence_all_valid"), "all_valid")
        current_occurrence_mode = getattr(self._template, "text_occurrence_mode", "best") or "best"
        for i in range(self.text_occurrence_combo.count()):
            if self.text_occurrence_combo.itemData(i) == current_occurrence_mode:
                self.text_occurrence_combo.setCurrentIndex(i)
                break
        occurrence_row.addWidget(self.text_occurrence_combo)
        occurrence_row.addStretch()
        ad_layout.addLayout(occurrence_row)
        occurrence_tip = QLabel(tr("template_text_occurrence_mode_tip"))
        occurrence_tip.setStyleSheet(f"font-size: 11px; color: {_c['text-tertiary']};")
        occurrence_tip.setWordWrap(True)
        ad_layout.addWidget(occurrence_tip)

        tab2_layout.addWidget(self._auto_detect_group)

        # ── Fixed placement group ──
        self._fixed_group = QWidget()
        fx_layout = QVBoxLayout(self._fixed_group)
        fx_layout.setContentsMargins(4, 8, 0, 0)
        fx_layout.setSpacing(8)

        # Anchor
        anchor_row = QHBoxLayout()
        anchor_row.setSpacing(8)
        anchor_row.addWidget(QLabel(tr("template_anchor_label")))
        self.anchor_combo = QComboBox()
        self.anchor_combo.setMinimumWidth(140)
        for val, label in [("top-left", tr("template_anchor_tl")),
                           ("top-center", tr("template_anchor_tc")),
                           ("top-right", tr("template_anchor_tr")),
                           ("center-left", tr("template_anchor_cl")),
                           ("center", tr("template_anchor_center")),
                           ("center-right", tr("template_anchor_cr")),
                           ("bottom-left", tr("template_anchor_bl")),
                           ("bottom-center", tr("template_anchor_bc")),
                           ("bottom-right", tr("template_anchor_br"))]:
            self.anchor_combo.addItem(label, val)
        for i in range(self.anchor_combo.count()):
            if self.anchor_combo.itemData(i) == self._template.fixed_anchor:
                self.anchor_combo.setCurrentIndex(i)
                break
        anchor_row.addWidget(self.anchor_combo)
        anchor_row.addStretch()
        fx_layout.addLayout(anchor_row)

        # Margins in cm
        margin_row = QHBoxLayout()
        margin_row.setSpacing(8)
        margin_row.addWidget(QLabel(tr("template_margins_label")))
        margin_row.addWidget(QLabel("X:"))
        self.margin_x_spin = QDoubleSpinBox()
        self.margin_x_spin.setRange(0, 15.0)
        self.margin_x_spin.setDecimals(2)
        self.margin_x_spin.setSingleStep(0.1)
        self.margin_x_spin.setValue(round(self._template.fixed_margin_x / 28.35, 2))
        self.margin_x_spin.setSuffix(" cm")
        margin_row.addWidget(self.margin_x_spin)
        margin_row.addSpacing(8)
        margin_row.addWidget(QLabel("Y:"))
        self.margin_y_spin = QDoubleSpinBox()
        self.margin_y_spin.setRange(0, 15.0)
        self.margin_y_spin.setDecimals(2)
        self.margin_y_spin.setSingleStep(0.1)
        self.margin_y_spin.setValue(round(self._template.fixed_margin_y / 28.35, 2))
        self.margin_y_spin.setSuffix(" cm")
        margin_row.addWidget(self.margin_y_spin)
        margin_row.addStretch()
        fx_layout.addLayout(margin_row)

        tab2_layout.addWidget(self._fixed_group)
        self._on_placement_toggle(self._template.use_auto_detect)
        tab2_layout.addStretch()
        self._tabs.addTab(tab2, tr("tmpl_tab_placement"))

        # ═══════════════════════════════════════════════════════════════════
        # TAB 2b: Matching Rules (filename patterns that trigger this template)
        # ═══════════════════════════════════════════════════════════════════
        tab_rules = QWidget()
        tab_rules_layout = QVBoxLayout(tab_rules)
        tab_rules_layout.setSpacing(8)
        tab_rules_layout.setContentsMargins(12, 12, 12, 12)

        # Tip label
        rules_tip = QLabel(tr("template_rules_tip"))
        rules_tip.setStyleSheet(f"font-size: 12px; color: {_c['text-tertiary']};")
        rules_tip.setWordWrap(True)
        tab_rules_layout.addWidget(rules_tip)

        # Rules table (3 cols: pattern, priority, enabled)
        self._rules_data = list(self._template.rules or [])
        self.rules_table = QTableWidget(len(self._rules_data), 3)
        self.rules_table.setHorizontalHeaderLabels([
            tr("template_rule_pattern"),
            tr("template_rule_priority"),
            tr("rule_col_active"),
        ])
        rh = self.rules_table.horizontalHeader()
        rh.setStretchLastSection(False)
        rh.setSectionResizeMode(0, rh.ResizeMode.Stretch)
        rh.setSectionResizeMode(1, rh.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(2, rh.ResizeMode.ResizeToContents)
        self.rules_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.rules_table.setAlternatingRowColors(True)
        self.rules_table.setMaximumHeight(180)
        self._populate_rules_table()
        tab_rules_layout.addWidget(self.rules_table)

        # Buttons row
        rules_btn_row = QHBoxLayout()
        btn_add_rule = QPushButton(f"+ {tr('template_add_rule')}")
        btn_add_rule.setStyleSheet(
            f"QPushButton {{ background-color: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 4px 12px; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {_c['success-600']}; }}"
        )
        btn_add_rule.clicked.connect(self._add_rule)
        rules_btn_row.addWidget(btn_add_rule)
        btn_remove_rule = QPushButton(f"\u2014 {tr('template_remove_rule')}")
        btn_remove_rule.setStyleSheet(
            f"QPushButton {{ background-color: {_c['error-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 4px 12px; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {_c['error-600']}; }}"
        )
        btn_remove_rule.clicked.connect(self._remove_rule)
        rules_btn_row.addWidget(btn_remove_rule)
        rules_btn_row.addStretch()
        tab_rules_layout.addLayout(rules_btn_row)

        # Test field: enter a filename and see if it matches any rule
        test_group = QGroupBox(tr("template_test_filename"))
        test_lay = QHBoxLayout(test_group)
        self._test_input = QLineEdit()
        self._test_input.setPlaceholderText("e.g., contract_2024.pdf")
        self._test_input.textChanged.connect(self._test_rules)
        test_lay.addWidget(self._test_input, 1)
        self._test_result = QLabel("")
        self._test_result.setMinimumWidth(120)
        test_lay.addWidget(self._test_result)
        tab_rules_layout.addWidget(test_group)

        tab_rules_layout.addStretch()
        self._tabs.addTab(tab_rules, tr("tmpl_tab_rules"))

        # ═══════════════════════════════════════════════════════════════════
        # TAB 3: Conditions (per-filename overrides within template)
        # ═══════════════════════════════════════════════════════════════════
        tab4 = QWidget()
        tab4_layout = QVBoxLayout(tab4)
        tab4_layout.setSpacing(6)
        tab4_layout.setContentsMargins(12, 12, 12, 12)

        cond_tip = QLabel(tr("tmpl_cond_rules_tip"))
        cond_tip.setStyleSheet(f"font-size: 12px; color: {_c['text-tertiary']};")
        cond_tip.setWordWrap(True)
        tab4_layout.addWidget(cond_tip)

        # ── Conditional rules table (5 cols) — includes merged legacy rules ──
        _merged_cond = list(self._template.conditional_rules or [])
        for _rd in (self._template.rules or []):
            if isinstance(_rd, dict) and _rd.get("pattern", "").strip():
                _merged_cond.append({
                    "id": _rd.get("id", ""),
                    "pattern": _rd["pattern"],
                    "priority": _rd.get("priority", 0),
                    "enabled": _rd.get("enabled", True),
                    "action": "sign",
                })
        self._cond_rules_data = _merged_cond
        self.cond_rules_table = QTableWidget(len(self._cond_rules_data), 5)
        self.cond_rules_table.setHorizontalHeaderLabels([
            tr("rule_col_pattern_short"),
            tr("rule_col_priority_short"),
            tr("cond_col_action"),
            tr("cond_col_placement_summary"),
            tr("rule_col_active"),
        ])
        priority_header = self.cond_rules_table.horizontalHeaderItem(1)
        if priority_header:
            priority_header.setToolTip(tr("cond_hint_priority"))
        ch = self.cond_rules_table.horizontalHeader()
        ch.setStretchLastSection(False)
        ch.setSectionResizeMode(0, ch.ResizeMode.Interactive)
        ch.setSectionResizeMode(1, ch.ResizeMode.ResizeToContents)
        ch.setSectionResizeMode(2, ch.ResizeMode.ResizeToContents)
        ch.setSectionResizeMode(3, ch.ResizeMode.Stretch)
        ch.setSectionResizeMode(4, ch.ResizeMode.ResizeToContents)
        self.cond_rules_table.setColumnWidth(0, 180)
        self.cond_rules_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.cond_rules_table.setAlternatingRowColors(True)
        self.cond_rules_table.setMaximumHeight(160)
        self._populate_cond_rules_table()
        self.cond_rules_table.currentCellChanged.connect(self._on_cond_rule_selected)
        tab4_layout.addWidget(self.cond_rules_table)

        # Buttons row
        cond_btn_row = QHBoxLayout()
        btn_add_cond = QPushButton(f"+ {tr('rule_add')}")
        btn_add_cond.setStyleSheet(
            f"QPushButton {{ background-color: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 4px 12px; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {_c['success-600']}; }}"
        )
        btn_add_cond.clicked.connect(self._add_cond_rule)
        cond_btn_row.addWidget(btn_add_cond)
        btn_remove_cond = QPushButton(f"\u2014 {tr('rule_remove')}")
        btn_remove_cond.setStyleSheet(
            f"QPushButton {{ background-color: {_c['error-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 4px 12px; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {_c['error-600']}; }}"
        )
        btn_remove_cond.clicked.connect(self._remove_cond_rule)
        cond_btn_row.addWidget(btn_remove_cond)
        cond_btn_row.addStretch()
        tab4_layout.addLayout(cond_btn_row)

        # ── Detail panel for selected conditional rule ──
        # Layout: each row = [label | control | hint] side-by-side (no hint rows below)
        self._cond_detail_widget = QWidget()
        detail_grid = QGridLayout(self._cond_detail_widget)
        detail_grid.setSpacing(4)
        detail_grid.setContentsMargins(4, 8, 4, 4)
        detail_grid.setColumnStretch(0, 0)   # label
        detail_grid.setColumnStretch(1, 1)   # control
        detail_grid.setColumnStretch(2, 1)   # hint

        _hs = f"font-size: 11px; color: {_c['text-tertiary']}; padding: 0 0 0 6px;"
        _row = 0

        # ── Pattern name ──
        self._cond_pattern_edit = QLineEdit()
        self._cond_pattern_edit.setPlaceholderText("ex: Proces verbal, Aviz, Contract")
        self._cond_pattern_edit.setStyleSheet(f"QLineEdit {{ font-weight: 600; font-size: 12px; color: {_c['primary-500']}; }}")
        detail_grid.addWidget(QLabel(tr("cond_label_name")), _row, 0)
        detail_grid.addWidget(self._cond_pattern_edit, _row, 1)
        _h = QLabel(tr("cond_hint_name")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Filename variants ──
        self._cond_name_variants = QTextEdit()
        self._cond_name_variants.setMaximumHeight(50)
        self._cond_name_variants.setPlaceholderText("ex: proces\n     aviz")
        detail_grid.addWidget(QLabel(tr("cond_label_filename_variants")), _row, 0, Qt.AlignmentFlag.AlignTop)
        detail_grid.addWidget(self._cond_name_variants, _row, 1)
        _h = QLabel(tr("cond_hint_filename_variants")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2, Qt.AlignmentFlag.AlignTop)
        _row += 1

        # ── String variants ──
        self._cond_string_variants = QTextEdit()
        self._cond_string_variants.setMaximumHeight(50)
        self._cond_string_variants.setPlaceholderText(
            'ex: Mihai Andrei Popescu\n"Header document\nsemnatura comisiei"'
        )
        detail_grid.addWidget(QLabel(tr("cond_label_string_variants")), _row, 0, Qt.AlignmentFlag.AlignTop)
        detail_grid.addWidget(self._cond_string_variants, _row, 1)
        _h = QLabel(tr("cond_hint_string_variants")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2, Qt.AlignmentFlag.AlignTop)
        _row += 1

        # ── Match mode ──
        self._cond_negate = QComboBox()
        self._cond_negate.addItem(tr("cond_match_contains"), False)
        self._cond_negate.addItem(tr("cond_match_not_contains"), True)
        detail_grid.addWidget(QLabel(tr("cond_label_match_mode")), _row, 0)
        detail_grid.addWidget(self._cond_negate, _row, 1)
        _h = QLabel(tr("cond_hint_match_mode")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Action ──
        self._cond_action_combo = QComboBox()
        self._cond_action_combo.addItem(tr("cond_action_sign"), "sign")
        self._cond_action_combo.addItem(tr("cond_action_skip"), "skip")
        self._cond_action_combo.currentIndexChanged.connect(self._on_cond_action_changed)
        detail_grid.addWidget(QLabel(tr("cond_detail_action")), _row, 0)
        detail_grid.addWidget(self._cond_action_combo, _row, 1)
        _h = QLabel(tr("cond_hint_action")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Stamp override ──
        self._cond_stamp_combo = QComboBox()
        self._cond_stamp_combo.addItem(tr("cond_inherit"), "")
        for s in self._available_stamps:
            self._cond_stamp_combo.addItem(s, s)
        detail_grid.addWidget(QLabel(tr("cond_label_stamp")), _row, 0)
        detail_grid.addWidget(self._cond_stamp_combo, _row, 1)
        _h = QLabel(tr("cond_hint_stamp")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Placement mode ──
        self._cond_placement_combo = QComboBox()
        self._cond_placement_combo.addItem(tr("cond_inherit"), "inherit")
        self._cond_placement_combo.addItem(tr("template_auto_detect_tip"), "auto_detect")
        self._cond_placement_combo.addItem(tr("tmpl_fixed_placement"), "fixed")
        self._cond_placement_combo.currentIndexChanged.connect(self._on_cond_placement_changed)
        detail_grid.addWidget(QLabel(tr("cond_label_placement")), _row, 0)
        detail_grid.addWidget(self._cond_placement_combo, _row, 1)
        _h = QLabel(tr("cond_hint_placement")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Auto-detect side ──
        self._cond_side_combo = QComboBox()
        self._cond_side_combo.addItem(tr("cond_inherit"), "")
        for val, label in [("right", tr("template_side_right")),
                           ("left", tr("template_side_left")),
                           ("top", tr("template_side_top")),
                           ("bottom", tr("template_side_bottom"))]:
            self._cond_side_combo.addItem(label, val)
        detail_grid.addWidget(QLabel(tr("cond_label_side")), _row, 0)
        detail_grid.addWidget(self._cond_side_combo, _row, 1)
        _h = QLabel(tr("cond_hint_side")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Offset X/Y ──
        offset_cond_w = QWidget()
        offset_cond_row = QHBoxLayout(offset_cond_w)
        offset_cond_row.setContentsMargins(0, 0, 0, 0)
        offset_cond_row.addWidget(QLabel("X:"))
        self._cond_offset_x = QDoubleSpinBox()
        self._cond_offset_x.setRange(-7.0, 7.0)
        self._cond_offset_x.setDecimals(2)
        self._cond_offset_x.setSingleStep(0.1)
        self._cond_offset_x.setSuffix(" cm")
        offset_cond_row.addWidget(self._cond_offset_x)
        offset_cond_row.addWidget(QLabel("Y:"))
        self._cond_offset_y = QDoubleSpinBox()
        self._cond_offset_y.setRange(-7.0, 7.0)
        self._cond_offset_y.setDecimals(2)
        self._cond_offset_y.setSingleStep(0.1)
        self._cond_offset_y.setSuffix(" cm")
        offset_cond_row.addWidget(self._cond_offset_y)
        offset_cond_row.addStretch()
        detail_grid.addWidget(QLabel(tr("cond_label_offset")), _row, 0)
        detail_grid.addWidget(offset_cond_w, _row, 1)
        _h = QLabel(tr("cond_hint_offset")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Fixed anchor ──
        self._cond_anchor_combo = QComboBox()
        self._cond_anchor_combo.addItem(tr("cond_inherit"), "")
        for val, label in [("top-left", tr("template_anchor_tl")),
                           ("top-center", tr("template_anchor_tc")),
                           ("top-right", tr("template_anchor_tr")),
                           ("center-left", tr("template_anchor_cl")),
                           ("center", tr("template_anchor_center")),
                           ("center-right", tr("template_anchor_cr")),
                           ("bottom-left", tr("template_anchor_bl")),
                           ("bottom-center", tr("template_anchor_bc")),
                           ("bottom-right", tr("template_anchor_br"))]:
            self._cond_anchor_combo.addItem(label, val)
        detail_grid.addWidget(QLabel(tr("cond_label_anchor")), _row, 0)
        detail_grid.addWidget(self._cond_anchor_combo, _row, 1)
        _h = QLabel(tr("cond_hint_anchor")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Fixed margins ──
        margins_cond_w = QWidget()
        margins_cond_row = QHBoxLayout(margins_cond_w)
        margins_cond_row.setContentsMargins(0, 0, 0, 0)
        margins_cond_row.addWidget(QLabel("X:"))
        self._cond_margin_x = QDoubleSpinBox()
        self._cond_margin_x.setRange(0, 15.0)
        self._cond_margin_x.setDecimals(2)
        self._cond_margin_x.setSingleStep(0.1)
        self._cond_margin_x.setSuffix(" cm")
        margins_cond_row.addWidget(self._cond_margin_x)
        margins_cond_row.addWidget(QLabel("Y:"))
        self._cond_margin_y = QDoubleSpinBox()
        self._cond_margin_y.setRange(0, 15.0)
        self._cond_margin_y.setDecimals(2)
        self._cond_margin_y.setSingleStep(0.1)
        self._cond_margin_y.setSuffix(" cm")
        margins_cond_row.addWidget(self._cond_margin_y)
        margins_cond_row.addStretch()
        detail_grid.addWidget(QLabel(tr("cond_label_margins")), _row, 0)
        detail_grid.addWidget(margins_cond_w, _row, 1)
        _h = QLabel(tr("cond_hint_margins")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Scale ──
        self._cond_scale_spin = QDoubleSpinBox()
        self._cond_scale_spin.setRange(0.0, 3.0)
        self._cond_scale_spin.setDecimals(2)
        self._cond_scale_spin.setSingleStep(0.1)
        self._cond_scale_spin.setSpecialValueText(tr("cond_inherit"))
        detail_grid.addWidget(QLabel(tr("cond_label_scale")), _row, 0)
        detail_grid.addWidget(self._cond_scale_spin, _row, 1)
        _h = QLabel(tr("cond_hint_scale")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)
        _row += 1

        # ── Page selection ──
        self._cond_page_combo = QComboBox()
        self._cond_page_combo.addItem(tr("cond_inherit"), "")
        for val, label in [("all", tr("template_all_pages")),
                           ("first", tr("template_first_page")),
                           ("last", tr("template_last_page")),
                           ("text_pages", tr("template_text_pages") if tr("template_text_pages") != "template_text_pages" else "Pages with relevant text"),
                           ("best_match", tr("template_best_match"))]:
            self._cond_page_combo.addItem(label, val)
        detail_grid.addWidget(QLabel(tr("cond_label_pages")), _row, 0)
        detail_grid.addWidget(self._cond_page_combo, _row, 1)
        _h = QLabel(tr("cond_hint_pages")); _h.setStyleSheet(_hs); _h.setWordWrap(True)
        detail_grid.addWidget(_h, _row, 2)

        tab4_layout.addWidget(self._cond_detail_widget)
        self._cond_detail_widget.setVisible(False)  # hidden until row selected
        tab4_layout.addStretch()
        # self._tabs.addTab(tab4, tr("tmpl_tab_conditional"))  # hidden — future version

        # (OK/Cancel buttons are in the top bar)

    # ── Rules table helpers ──

    def _populate_rules_table(self):
        self.rules_table.setRowCount(len(self._rules_data))
        for i, rd in enumerate(self._rules_data):
            rd = rd if isinstance(rd, dict) else {}
            # Pattern — editable text
            self.rules_table.setItem(i, 0, QTableWidgetItem(rd.get("pattern", "")))
            # Priority — editable number as plain text
            prio_item = QTableWidgetItem(str(rd.get("priority", 0)))
            prio_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rules_table.setItem(i, 1, prio_item)
            # Active — checkable item (no widget, native table checkbox)
            active_item = QTableWidgetItem()
            active_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            active_item.setCheckState(
                Qt.CheckState.Checked if rd.get("enabled", True) else Qt.CheckState.Unchecked
            )
            self.rules_table.setItem(i, 2, active_item)

    def _add_rule(self):
        self._rules_data.append({"pattern": "", "priority": 0, "enabled": True})
        self._populate_rules_table()
        # Scroll to and select the new row
        new_row = len(self._rules_data) - 1
        self.rules_table.setCurrentCell(new_row, 0)
        self.rules_table.scrollToItem(self.rules_table.item(new_row, 0))

    def _remove_rule(self):
        row = self.rules_table.currentRow()
        if 0 <= row < len(self._rules_data):
            del self._rules_data[row]
            self._populate_rules_table()

    def _test_rules(self, filename: str):
        """Test all rules against the entered filename and show result."""
        if not filename.strip():
            self._test_result.setText("")
            self._test_result.setStyleSheet("")
            return
        matched = False
        for i in range(self.rules_table.rowCount()):
            pattern_item = self.rules_table.item(i, 0)
            pattern = pattern_item.text().strip() if pattern_item else ""
            if not pattern:
                continue
            active_item = self.rules_table.item(i, 2)
            if active_item and active_item.checkState() != Qt.CheckState.Checked:
                continue
            try:
                if re.search(pattern, filename, re.IGNORECASE):
                    matched = True
                    break
            except re.error:
                continue
        if matched:
            self._test_result.setText(tr("template_test_match"))
            self._test_result.setStyleSheet(
                "color: #16a34a; font-weight: 600; font-size: 13px;"
            )
        else:
            self._test_result.setText(tr("template_test_no_match"))
            self._test_result.setStyleSheet(
                "color: #dc2626; font-weight: 500; font-size: 13px;"
            )

    def _get_rules_from_table(self) -> list:
        rules = []
        for i in range(self.rules_table.rowCount()):
            pattern_item = self.rules_table.item(i, 0)
            pattern = pattern_item.text().strip() if pattern_item else ""
            prio_item = self.rules_table.item(i, 1)
            try:
                priority = int(prio_item.text()) if prio_item else 0
            except ValueError:
                priority = 0
            active_item = self.rules_table.item(i, 2)
            enabled = active_item.checkState() == Qt.CheckState.Checked if active_item else True
            if pattern:
                import uuid
                old_id = ""
                if i < len(self._rules_data) and isinstance(self._rules_data[i], dict):
                    old_id = self._rules_data[i].get("id", "")
                rules.append({
                    "id": old_id or str(uuid.uuid4())[:8],
                    "pattern": pattern,
                    "priority": priority,
                    "enabled": enabled,
                })
        return rules

    # ── Conditional rules table helpers ──

    def _populate_cond_rules_table(self):
        self.cond_rules_table.setRowCount(len(self._cond_rules_data))
        for i, rd in enumerate(self._cond_rules_data):
            rd = rd if isinstance(rd, dict) else {}
            self.cond_rules_table.setItem(i, 0, QTableWidgetItem(rd.get("pattern", "")))
            prio_item = QTableWidgetItem(str(rd.get("priority", 0)))
            prio_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cond_rules_table.setItem(i, 1, prio_item)
            # Action
            action_item = QTableWidgetItem(rd.get("action", "sign"))
            action_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            action_item.setFlags(action_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.cond_rules_table.setItem(i, 2, action_item)
            # Placement summary
            summary = self._cond_placement_summary(rd)
            sum_item = QTableWidgetItem(summary)
            sum_item.setFlags(sum_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.cond_rules_table.setItem(i, 3, sum_item)
            # Active
            active_item = QTableWidgetItem()
            active_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            active_item.setCheckState(
                Qt.CheckState.Checked if rd.get("enabled", True) else Qt.CheckState.Unchecked
            )
            self.cond_rules_table.setItem(i, 4, active_item)

    @staticmethod
    def _cond_placement_summary(rd: dict) -> str:
        """Generate a readable placement summary for conditional rule."""
        if rd.get("action") == "skip":
            return "\u2014"
        parts = []
        if rd.get("use_auto_detect") is True:
            side = rd.get("auto_detect_side", "")
            parts.append(f"auto/{side}" if side else "auto-detect")
        elif rd.get("use_auto_detect") is False:
            anchor = rd.get("fixed_anchor", "")
            parts.append(f"fixed/{anchor}" if anchor else "fixed")
        if rd.get("stamp_name"):
            parts.append(rd['stamp_name'])
        if rd.get("scale"):
            parts.append(f"{int(rd['scale'] * 100)}%")
        return ", ".join(parts) if parts else tr("cond_inherit")

    def _add_cond_rule(self):
        import uuid
        self._save_cond_detail_to_data()
        existing = [rd.get("priority", 0) for rd in self._cond_rules_data if isinstance(rd, dict)]
        next_priority = (max(existing) + 10) if existing else 10
        self._cond_rules_data.append({
            "id": str(uuid.uuid4())[:8],
            "pattern": "", "priority": next_priority, "enabled": True, "action": "sign",
        })
        self._populate_cond_rules_table()
        new_row = len(self._cond_rules_data) - 1
        self.cond_rules_table.setCurrentCell(new_row, 0)

    def _remove_cond_rule(self):
        row = self.cond_rules_table.currentRow()
        if 0 <= row < len(self._cond_rules_data):
            del self._cond_rules_data[row]
            self._populate_cond_rules_table()
            self._cond_detail_widget.setVisible(False)

    def _on_cond_rule_selected(self, current_row, current_col, prev_row, prev_col):
        """When a conditional rule row is selected, populate the detail panel."""
        # Save previous row's detail edits
        if 0 <= prev_row < len(self._cond_rules_data):
            self._save_cond_detail_to_data(prev_row)
        if 0 <= current_row < len(self._cond_rules_data):
            self._load_cond_detail_from_data(current_row)
            self._cond_detail_widget.setVisible(True)
        else:
            self._cond_detail_widget.setVisible(False)

    def _load_cond_detail_from_data(self, row: int):
        """Populate detail panel from cond_rules_data[row]."""
        rd = self._cond_rules_data[row] if isinstance(self._cond_rules_data[row], dict) else {}

        # Action
        action = rd.get("action", "sign")
        idx = self._cond_action_combo.findData(action)
        self._cond_action_combo.setCurrentIndex(idx if idx >= 0 else 0)

        # Stamp
        sn = rd.get("stamp_name", "") or ""
        idx = self._cond_stamp_combo.findData(sn)
        self._cond_stamp_combo.setCurrentIndex(idx if idx >= 0 else 0)

        # Placement mode
        if rd.get("use_auto_detect") is True:
            self._cond_placement_combo.setCurrentIndex(
                self._cond_placement_combo.findData("auto_detect"))
        elif rd.get("use_auto_detect") is False:
            self._cond_placement_combo.setCurrentIndex(
                self._cond_placement_combo.findData("fixed"))
        else:
            self._cond_placement_combo.setCurrentIndex(
                self._cond_placement_combo.findData("inherit"))

        # Side
        side = rd.get("auto_detect_side", "") or ""
        idx = self._cond_side_combo.findData(side)
        self._cond_side_combo.setCurrentIndex(idx if idx >= 0 else 0)

        # Offsets (pt -> cm)
        ox = rd.get("auto_detect_offset_x")
        self._cond_offset_x.setValue(round(ox / 28.35, 2) if ox is not None else 0.0)
        oy = rd.get("auto_detect_offset_y")
        self._cond_offset_y.setValue(round(oy / 28.35, 2) if oy is not None else 0.0)

        # Fixed anchor
        anchor = rd.get("fixed_anchor", "") or ""
        idx = self._cond_anchor_combo.findData(anchor)
        self._cond_anchor_combo.setCurrentIndex(idx if idx >= 0 else 0)

        # Fixed margins (pt -> cm)
        mx = rd.get("fixed_margin_x")
        self._cond_margin_x.setValue(round(mx / 28.35, 2) if mx is not None else 0.0)
        my = rd.get("fixed_margin_y")
        self._cond_margin_y.setValue(round(my / 28.35, 2) if my is not None else 0.0)

        # Scale (0 = inherit)
        self._cond_scale_spin.setValue(rd.get("scale") or 0.0)

        # Page selection
        ps = rd.get("page_selection", "") or ""
        idx = self._cond_page_combo.findData(ps)
        self._cond_page_combo.setCurrentIndex(idx if idx >= 0 else 0)

        # Name variants
        nv = rd.get("name_variants")
        self._cond_name_variants.setPlainText(format_text_variants(nv or []))
        # String variants
        sv = rd.get("string_variants")
        self._cond_string_variants.setPlainText(format_text_variants(sv or []))
        # Pattern from data (editable)
        self._cond_pattern_edit.setText(rd.get("pattern", ""))
        # Negate match
        self._cond_negate.setCurrentIndex(1 if rd.get("negate_match") else 0)

        self._on_cond_action_changed()

    def _save_cond_detail_to_data(self, row: int = -1):
        """Save detail panel back to cond_rules_data[row]."""
        if row < 0:
            row = self.cond_rules_table.currentRow()
        if row < 0 or row >= len(self._cond_rules_data):
            return
        rd = self._cond_rules_data[row]
        if not isinstance(rd, dict):
            return

        # Read pattern from the detail panel QLineEdit (primary source)
        rd["pattern"] = self._cond_pattern_edit.text().strip()
        # Sync back to table col 0
        pattern_item = self.cond_rules_table.item(row, 0)
        if pattern_item:
            pattern_item.setText(rd["pattern"])
        prio_item = self.cond_rules_table.item(row, 1)
        if prio_item:
            try:
                rd["priority"] = int(prio_item.text())
            except ValueError:
                rd["priority"] = 0
        active_item = self.cond_rules_table.item(row, 4)
        if active_item:
            rd["enabled"] = active_item.checkState() == Qt.CheckState.Checked

        # Detail panel values
        rd["action"] = self._cond_action_combo.currentData() or "sign"

        sn = self._cond_stamp_combo.currentData()
        rd["stamp_name"] = sn if sn else None

        pm = self._cond_placement_combo.currentData()
        if pm == "auto_detect":
            rd["use_auto_detect"] = True
        elif pm == "fixed":
            rd["use_auto_detect"] = False
        else:
            rd.pop("use_auto_detect", None)

        side = self._cond_side_combo.currentData()
        rd["auto_detect_side"] = side if side else None

        ox = self._cond_offset_x.value()
        rd["auto_detect_offset_x"] = round(ox * 28.35, 1) if ox != 0.0 else None
        oy = self._cond_offset_y.value()
        rd["auto_detect_offset_y"] = round(oy * 28.35, 1) if oy != 0.0 else None

        anchor = self._cond_anchor_combo.currentData()
        rd["fixed_anchor"] = anchor if anchor else None

        mx = self._cond_margin_x.value()
        rd["fixed_margin_x"] = round(mx * 28.35, 1) if mx != 0.0 else None
        my = self._cond_margin_y.value()
        rd["fixed_margin_y"] = round(my * 28.35, 1) if my != 0.0 else None

        scale = self._cond_scale_spin.value()
        rd["scale"] = scale if scale > 0.0 else None

        ps = self._cond_page_combo.currentData()
        rd["page_selection"] = ps if ps else None

        nv_text = self._cond_name_variants.toPlainText().strip()
        rd["name_variants"] = parse_text_variants(nv_text) if nv_text else None
        sv_text = self._cond_string_variants.toPlainText().strip()
        rd["string_variants"] = parse_text_variants(sv_text) if sv_text else None
        rd["negate_match"] = bool(self._cond_negate.currentIndex() == 1)

        # Update the table's summary column
        sum_item = self.cond_rules_table.item(row, 3)
        if sum_item:
            sum_item.setText(self._cond_placement_summary(rd))
        action_item = self.cond_rules_table.item(row, 2)
        if action_item:
            action_item.setText(rd.get("action", "sign"))

    def _on_cond_action_changed(self):
        """Show/hide placement fields based on action."""
        is_skip = (self._cond_action_combo.currentData() == "skip")
        # Hide placement controls if action is skip
        for w in (self._cond_stamp_combo, self._cond_placement_combo,
                  self._cond_side_combo, self._cond_anchor_combo,
                  self._cond_scale_spin, self._cond_page_combo,
                  self._cond_name_variants, self._cond_string_variants,
                  self._cond_offset_x, self._cond_offset_y,
                  self._cond_margin_x, self._cond_margin_y):
            w.setEnabled(not is_skip)

    def _on_cond_placement_changed(self):
        """Show/hide auto-detect vs fixed fields based on placement mode."""
        pm = self._cond_placement_combo.currentData()
        is_auto = (pm == "auto_detect")
        is_fixed = (pm == "fixed")
        self._cond_side_combo.setEnabled(is_auto)
        self._cond_offset_x.setEnabled(is_auto)
        self._cond_offset_y.setEnabled(is_auto)
        self._cond_anchor_combo.setEnabled(is_fixed)
        self._cond_margin_x.setEnabled(is_fixed)
        self._cond_margin_y.setEnabled(is_fixed)

    def _get_cond_rules_from_data(self) -> list:
        """Return cleaned conditional rules ready for saving."""
        # Commit any pending table edits first
        if self.cond_rules_table.state() == self.cond_rules_table.State.EditingState:
            self.cond_rules_table.closePersistentEditor(self.cond_rules_table.currentItem())
        self._save_cond_detail_to_data()  # save current selection
        result = []
        for rd in self._cond_rules_data:
            if not isinstance(rd, dict):
                continue
            has_pattern = bool(rd.get("pattern", "").strip())
            has_string_variants = bool(rd.get("string_variants"))
            has_filename_variants = bool(rd.get("name_variants"))
            # Keep the rule if it has a pattern, string_variants, or filename_variants
            if not has_pattern and not has_string_variants and not has_filename_variants:
                continue
            # Clean: remove None values for compact JSON
            clean = {k: v for k, v in rd.items() if v is not None}
            if "id" not in clean:
                import uuid
                clean["id"] = str(uuid.uuid4())[:8]
            result.append(clean)
        return result

    # ── Other helpers ──

    def _browse_tmpl_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("profile_logo_browse"),
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.svg *.bmp);;All files (*)",
        )
        if path:
            self._tmpl_logo_path.setText(path)
            self._update_tmpl_logo_preview()

    def _clear_tmpl_logo(self):
        self._tmpl_logo_path.setText("")
        self._update_tmpl_logo_preview()

    def _update_tmpl_logo_preview(self):
        """Logo preview removed — method kept as no-op for compat."""
        pass

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(
            self,
            tr("template_browse_output"),
            self._initial_folder_for_dialog(
                self.output_edit.text() if hasattr(self, "output_edit") else "",
                getattr(self._template, "output_dir", ""),
            ),
        )
        if d:
            self.output_edit.setText(d)

    def _initial_folder_for_dialog(self, *candidates: str) -> str:
        for candidate in candidates:
            path = os.path.expanduser((candidate or "").strip())
            if path and os.path.isdir(path):
                return path
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        return downloads if os.path.isdir(downloads) else os.path.expanduser("~")

    def _on_placement_toggle(self, checked: bool):
        """Show/hide placement-specific options."""
        self._auto_detect_group.setVisible(checked)
        self._fixed_group.setVisible(not checked)

    def _on_accept(self):
        name = self.name_edit.text().strip()
        if not name:
            _styled_warning(self, tr("info"), tr("template_name_required"))
            return
        self.accept()

    def get_template(self) -> SigningTemplate:
        """Build a SigningTemplate from the dialog's current values."""
        t = self._template.clone() if self._template.id else SigningTemplate()
        t.name = self.name_edit.text().strip()
        t.description = self.desc_edit.text().strip()
        t.stamp_name = self.stamp_combo.currentText() if self.stamp_combo.currentIndex() > 0 else ""
        t.signing_mode = self.mode_combo.currentData() or "auto"
        t.page_selection = self.page_combo.currentData() or "all"
        if t.page_selection == "custom":
            t.page_number = self._page_spin.value()
        t.logo_path = self._tmpl_logo_path.text().strip()
        t.output_dir = self.output_edit.text().strip()
        t.scale = self.scale_slider.value() / 100.0
        t.rotation = self.rotation_spin.value() % 360
        t.show_preview = self.preview_check.isChecked()
        # Placement
        t.use_auto_detect = self.auto_detect_check.isChecked()
        t.auto_detect_side = self.side_combo.currentData() or "right"
        # Convert cm -> pt (1 cm = 28.35 pt)
        t.auto_detect_offset_x = round(self.ad_offset_x_spin.value() * 28.35, 1)
        t.auto_detect_offset_y = round(self.ad_offset_y_spin.value() * 28.35, 1)
        t.fixed_anchor = self.anchor_combo.currentData() or "bottom-right"
        t.fixed_margin_x = round(self.margin_x_spin.value() * 28.35, 1)
        t.fixed_margin_y = round(self.margin_y_spin.value() * 28.35, 1)
        # Name variants
        nv_text = self.name_variants_edit.toPlainText().strip()
        t.name_variants = parse_text_variants(nv_text)
        t.text_match_mode = self.text_match_mode_combo.currentData() or "any_full"
        t.text_occurrence_mode = self.text_occurrence_combo.currentData() or "best"
        # Per-template matching rules (filename patterns that trigger this template)
        t.rules = self._get_rules_from_table()
        # Conditional rules (per-filename overrides)
        t.conditional_rules = self._get_cond_rules_from_data()
        t.builtin = False
        if not t.id:
            from ...core.template.templates import _make_id
            t.id = _make_id(t.name)
        return t
