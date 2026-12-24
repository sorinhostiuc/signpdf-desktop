"""
SignPDF — SigningWorker thread (extracted from main_window.py).
Background thread for batch signing operations.
"""
from __future__ import annotations

import os
import logging
import stat
import time
from pathlib import Path
from typing import Iterable, List, Optional, Dict, Tuple

from PySide6.QtCore import QThread, Signal, QMutex, QWaitCondition

from ..core.fs_access import classify_write_error, create_temp_file
from ..core.signer import SigningEngine, SigningResult
from ..core.stamp.model import DocumentConfig
from ..core.i18n import tr
from ..core.converter import is_conversion_temp_path

log = logging.getLogger(__name__)


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def free_output_path(path: str, used: Iterable[str] = ()) -> str:
    """*path*, or "name (2).pdf" when another document already has that name.

    Two folders can hold files with the same name, and a signed file from an
    earlier run must not disappear under a new one.
    """
    target = Path(path)
    candidate = target
    number = 2
    while candidate.exists() or _path_key(str(candidate)) in used:
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
        number += 1
    return str(candidate)


def resolve_signing_output_target(
    pdf_path: str,
    output_dir: str,
    original_paths_map: Optional[Dict[str, str]] = None,
    overwrite_original: bool = False,
) -> Tuple[str, str, bool, str]:
    """Resolve source path, final output path, overwrite flag, and output directory.

    Signed files keep the original stem. If that means the output PDF is the
    source PDF itself, the worker signs to a temporary file and replaces the
    source only after a successful signing pass.
    """
    original_paths_map = original_paths_map or {}
    source_path = original_paths_map.get(pdf_path, pdf_path)
    source = Path(source_path)
    is_converted = pdf_path in original_paths_map
    can_overwrite_source = (
        bool(overwrite_original)
        and not is_converted
        and source.suffix.lower() == ".pdf"
    )
    if can_overwrite_source:
        return source_path, str(source), True, str(source.parent)

    if output_dir and not is_converted:
        output_dir_for_file = output_dir
    else:
        output_dir_for_file = str(source.parent)

    # Keep ".PDF" as it is: on most disks "a.pdf" and "a.PDF" are one file.
    name = source.name if source.suffix.lower() == ".pdf" else f"{source.stem}.pdf"
    output_path = str(Path(output_dir_for_file) / name)
    if source.suffix.lower() == ".pdf" and _same_path(output_path, str(source)):
        return source_path, output_path, True, output_dir_for_file
    return source_path, output_path, False, output_dir_for_file


def _clear_readonly(path: str) -> None:
    """Drop the read-only bit so a replace is not refused over it."""
    try:
        mode = os.stat(path).st_mode
        if not mode & stat.S_IWRITE:
            os.chmod(path, mode | stat.S_IWRITE)
    except OSError:
        pass


def replace_original_file(temp_path: str, target_path: str) -> None:
    """Put the signed PDF in place of the original, despite Windows locks.

    os.replace has to delete the target, and Windows refuses that while any
    process holds the file open without FILE_SHARE_DELETE. A PDF reader, a
    sync client, an antivirus scan and the preview pane of this very app all
    open files that way, so the rename can fail on a file the user is fully
    allowed to modify.

    Rewriting the bytes of the existing file needs write access only, no
    delete, so it goes through in cases where the rename cannot. It is not
    atomic, hence the order below: the signed bytes are read in full first,
    and the temporary file is kept until the rewrite has been flushed.

    Raises OSError when neither route works.
    """
    last_error: Optional[OSError] = None
    for attempt in range(5):
        try:
            os.replace(temp_path, target_path)
            return
        except OSError as exc:
            # A sync client or a virus scanner usually lets go within a
            # moment, so a short wait is worth more than a second failure.
            last_error = exc
            _clear_readonly(target_path)
            time.sleep(0.15 * (attempt + 1))

    try:
        with open(temp_path, "rb") as handle:
            payload = handle.read()
        with open(target_path, "r+b") as handle:
            handle.write(payload)
            handle.truncate()
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        raise (last_error or exc) from exc
    os.remove(temp_path)


def keep_signed_copy(temp_path: str, source_path: str) -> str:
    """Rename a leftover temp file to something the user can recognise.

    When the original cannot be overwritten, this file is the whole result of
    the run, and a hidden ".name.signpdf-ab12cd34.pdf" reads as debris rather
    than as the signed document.
    """
    source = Path(source_path)
    candidate = source.with_name(f"{source.stem}_signed.pdf")
    counter = 2
    while candidate.exists():
        candidate = source.with_name(f"{source.stem}_signed ({counter}).pdf")
        counter += 1
    try:
        os.replace(temp_path, str(candidate))
    except OSError:
        return temp_path
    return str(candidate)


def apply_post_sign_verification(result: SigningResult, verification) -> None:
    """Populate SigningResult verification fields from all PDF signatures."""
    signatures = list(getattr(verification, "signatures", []) or [])
    if not signatures:
        error = getattr(verification, "error", "") or ""
        if error:
            result.verify_ok = None
            result.verify_error = error
        return

    result.signature_count = len(signatures)
    result.timestamp_count = sum(1 for sig in signatures if getattr(sig, "has_timestamp", False))

    created_fields = set(getattr(result, "created_signature_fields", []) or [])
    if created_fields:
        policy_signatures = [
            sig for sig in signatures
            if getattr(sig, "field_name", "") in created_fields
        ]
    else:
        # Compatibility fallback for callers/tests that did not originate in
        # SigningEngine and therefore cannot identify newly created fields.
        policy_signatures = signatures

    result.new_signature_count = len(policy_signatures)
    result.new_timestamp_count = sum(
        1 for sig in policy_signatures if getattr(sig, "has_timestamp", False)
    )
    result.timestamped = bool(policy_signatures) and (
        result.new_timestamp_count == result.new_signature_count
    )

    invalid = [
        sig for sig in signatures
        if not bool(getattr(sig, "integrity_ok", False) and getattr(sig, "signature_valid", False))
    ]
    issues = []
    if invalid:
        result.verify_ok = False
        for sig in invalid[:3]:
            field = getattr(sig, "field_name", "") or "signature"
            detail = (
                getattr(sig, "status_summary", "")
                or getattr(sig, "error", "")
                or "invalid signature"
            )
            issues.append(f"{field}: {detail}")
        if len(invalid) > 3:
            issues.append(f"+{len(invalid) - 3} more invalid signature(s)")
    else:
        result.verify_ok = True

    if (
        getattr(result, "tsa_required", False)
        and result.new_timestamp_count < result.new_signature_count
    ):
        missing = result.new_signature_count - result.new_timestamp_count
        issues.append(
            f"missing timestamp on {missing}/{result.new_signature_count} "
            f"new signature(s)"
        )
        result.verify_ok = False

    if getattr(result, "ltv_requested", False) and not getattr(result, "ltv_applied", False):
        issues.append("LTV requested but not applied")
        result.verify_ok = False

    result.policy_issues = issues
    result.verify_error = "; ".join(issues) if issues else None
    timestamp_text = (
        f"new timestamp {result.new_timestamp_count}/{result.new_signature_count}; "
        f"total timestamp {result.timestamp_count}/{result.signature_count}"
    )
    result.verify_details = (
        f"{result.signature_count} sig(s), "
        f"{'all valid' if result.verify_ok else 'ISSUES DETECTED'}, "
        f"{timestamp_text}"
    )
    if result.verify_error:
        result.verify_details += f" — {result.verify_error}"


class SigningWorker(QThread):
    """Run batch signing in background thread."""
    progress = Signal(int, int, str)       # current, total, message
    file_done = Signal(int, int, str, str, str) # current, total, filename, status_repr, output_path
    finished_all = Signal(list)            # list[SigningResult]
    error = Signal(str)
    # Signal to ask GUI for a decision when name is not found
    # Args: pdf_path, filename, stamp_name, page_num, total_pages, variants_csv
    name_not_found = Signal(str, str, str, int, int, str)
    # Signal to ask GUI for confirmation when multiple instances found
    # Args: pdf_path, filename, stamp_name, page_num, total_pages, x_pt, y_pt, variant_found, all_count
    name_found_confirm = Signal(str, str, str, int, int, float, float, str, int)
    # Non-blocking signal: a stamp was placed on a page (for preview update)
    # Args: pdf_path, filename, page_num_1based, total_pages, stamp_x, stamp_y
    page_stamped = Signal(str, str, int, int, float, float)
    # Signal for manual control: ask user to confirm placement before each file
    # Args: pdf_path, filename, file_index_1based, total_files
    manual_placement_request = Signal(str, str, int, int)
    # Detailed progress with timing info
    # Args: current, total, elapsed_this_file, eta_seconds
    progress_detail = Signal(int, int, float, float)

    def __init__(
        self,
        engine: SigningEngine,
        pdf_paths: List[str],
        output_dir: str,
        doc_config: DocumentConfig,
        original_paths_map: Optional[Dict[str, str]] = None,
        manual_control: bool = False,
        doc_configs_by_path: Optional[Dict[str, DocumentConfig]] = None,
        overwrite_original: bool = False,
    ):
        super().__init__()
        self.engine = engine
        self.pdf_paths = pdf_paths
        self.output_dir = output_dir
        self.doc_config = doc_config
        self.original_paths_map = original_paths_map or {}
        self.manual_control = manual_control
        self.doc_configs_by_path = doc_configs_by_path or {}
        self.overwrite_original = overwrite_original
        self._cancelled = False
        self._current_pdf_path: str = ""
        self._pdf_path_lock = QMutex()  # guards _current_pdf_path across threads
        # Synchronization for name-not-found dialog
        self._decision_mutex = QMutex()
        self._decision_cond = QWaitCondition()
        self._decision_result: Optional[str] = None  # action string
        self._decision_custom_x: Optional[float] = None
        self._decision_custom_y: Optional[float] = None

    def cancel(self):
        self._cancelled = True
        # Unblock if waiting for a decision
        self._decision_mutex.lock()
        self._decision_result = "cancel_all"
        self._decision_cond.wakeAll()
        self._decision_mutex.unlock()

    def provide_decision(self, action: str, custom_x: float = None, custom_y: float = None):
        """Called by GUI thread to provide the user's decision."""
        self._decision_mutex.lock()
        self._decision_result = action
        self._decision_custom_x = custom_x
        self._decision_custom_y = custom_y
        self._decision_cond.wakeAll()
        self._decision_mutex.unlock()

    def _set_current_pdf_path(self, path: str):
        """Thread-safe setter for _current_pdf_path."""
        self._pdf_path_lock.lock()
        try:
            self._current_pdf_path = path
        finally:
            self._pdf_path_lock.unlock()

    def _get_current_pdf_path(self) -> str:
        """Thread-safe getter for _current_pdf_path."""
        self._pdf_path_lock.lock()
        try:
            return self._current_pdf_path
        finally:
            self._pdf_path_lock.unlock()

    def _on_name_not_found(
        self, filename: str, stamp_name: str,
        page_num: int, total_pages: int,
        variants: List[str],
    ) -> 'NameNotFoundDecision':
        """Callback called from engine in the worker thread. Blocks until GUI replies."""
        from ..core.signer import NameNotFoundDecision, NameNotFoundAction
        if self._cancelled:
            return NameNotFoundDecision(action=NameNotFoundAction.CANCEL_ALL)

        # Reset decision
        self._decision_mutex.lock()
        self._decision_result = None
        self._decision_custom_x = None
        self._decision_custom_y = None
        self._decision_mutex.unlock()

        # Signal the GUI (runs in main thread) — include pdf_path for preview
        variants_csv = ", ".join(variants[:5])  # limit for display
        self.name_not_found.emit(
            self._get_current_pdf_path(), filename, stamp_name,
            page_num, total_pages, variants_csv,
        )

        # Block this thread until GUI provides a decision
        self._decision_mutex.lock()
        while self._decision_result is None:
            self._decision_cond.wait(self._decision_mutex)
        action_str = self._decision_result
        custom_x = self._decision_custom_x
        custom_y = self._decision_custom_y
        self._decision_mutex.unlock()

        return NameNotFoundDecision(
            action=NameNotFoundAction(action_str),
            custom_x=custom_x,
            custom_y=custom_y,
        )

    def _on_name_found_confirm(
        self, filename: str, stamp_name: str,
        page_num: int, total_pages: int,
        x: float, y: float,
        variant_found: str, all_count: int,
    ) -> 'NameNotFoundDecision':
        """Callback when multiple instances found — blocks until GUI confirms placement."""
        from ..core.signer import NameNotFoundDecision, NameNotFoundAction
        if self._cancelled:
            return NameNotFoundDecision(action=NameNotFoundAction.CANCEL_ALL)

        # Reset decision
        self._decision_mutex.lock()
        self._decision_result = None
        self._decision_custom_x = None
        self._decision_custom_y = None
        self._decision_mutex.unlock()

        # Signal GUI to show confirmation bar with pre-positioned stamp
        self.name_found_confirm.emit(
            self._get_current_pdf_path(), filename, stamp_name,
            page_num, total_pages, x, y, variant_found, all_count,
        )

        # Block until GUI provides a decision
        self._decision_mutex.lock()
        while self._decision_result is None:
            self._decision_cond.wait(self._decision_mutex)
        action_str = self._decision_result
        custom_x = self._decision_custom_x
        custom_y = self._decision_custom_y
        self._decision_mutex.unlock()

        return NameNotFoundDecision(
            action=NameNotFoundAction(action_str),
            custom_x=custom_x,
            custom_y=custom_y,
        )

    def _on_page_stamped(
        self, filename: str, page_num: int, total_pages: int,
        stamp_x: float, stamp_y: float,
    ):
        """Callback: stamp was placed on a page. Emit signal + brief pause for GUI update."""
        self.page_stamped.emit(
            self._get_current_pdf_path(), filename, page_num, total_pages, stamp_x, stamp_y,
        )
        # Brief pause to let the GUI event loop process the signal and update the preview.
        # Without this, all signals queue up and only the last page is visible.
        QThread.msleep(150)

    def run(self):
        try:
            import time
            self._start_time = time.monotonic()
            self._file_times = []

            results = []
            used_outputs: set = set()
            total = len(self.pdf_paths)
            output_dir_override = self.output_dir or ""
            if is_conversion_temp_path(output_dir_override):
                log.warning(
                    "Ignoring conversion temp directory as signing output: %s",
                    output_dir_override,
                )
                output_dir_override = ""
            if output_dir_override:
                os.makedirs(output_dir_override, exist_ok=True)

            for i, pdf_path in enumerate(self.pdf_paths):
                if self._cancelled:
                    break
                file_start = time.monotonic()
                self._set_current_pdf_path(pdf_path)
                filename = os.path.basename(pdf_path)
                current_doc_config = self.doc_configs_by_path.get(pdf_path, self.doc_config)
                self.progress.emit(i + 1, total, f"Signing: {filename}")

                # ── Manual control: pause per file only when placement is
                # genuinely indeterminate. If the user placed stamps via the
                # preview (page_positions populated) or picked Fixed mode (a
                # deterministic anchor), one decision applies to every file —
                # asking again per file contradicts the click-once mental
                # model. Pause only for auto-detect batches where per-file
                # adjustment is meaningful. ──
                _first_stamp_placement = (
                    current_doc_config.stamps[0].stamp_config.placement
                    if current_doc_config and current_doc_config.stamps
                    else None
                )
                _placement_is_deterministic = bool(
                    _first_stamp_placement and (
                        _first_stamp_placement.mode == "fixed"
                        or _first_stamp_placement.page_positions
                        or _first_stamp_placement.override_x is not None
                        or _first_stamp_placement.override_y is not None
                    )
                )
                if (self.manual_control and total > 1 and i > 0
                        and not _placement_is_deterministic):
                    self._decision_mutex.lock()
                    self._decision_result = None
                    self._decision_custom_x = None
                    self._decision_custom_y = None
                    self._decision_mutex.unlock()

                    self.manual_placement_request.emit(
                        pdf_path, filename, i + 1, total,
                    )

                    # Block until GUI provides placement confirmation
                    self._decision_mutex.lock()
                    while self._decision_result is None:
                        self._decision_cond.wait(self._decision_mutex)
                    _mp_action = self._decision_result
                    _mp_x = self._decision_custom_x
                    _mp_y = self._decision_custom_y
                    self._decision_mutex.unlock()

                    if _mp_action == "cancel_all":
                        self._cancelled = True
                        break
                    if _mp_action == "skip_file":
                        result = SigningResult(filename=filename)
                        result.success = False
                        result.name_skipped = True
                        result.skip_reason = tr("skip_reason_user_skipped")
                        result.output_path = ""
                        results.append(result)
                        self.file_done.emit(i + 1, total, filename, repr(result), "")
                        # Emit detailed progress with ETA for skipped file
                        elapsed = time.monotonic() - file_start
                        self._file_times.append(elapsed)
                        avg = sum(self._file_times) / len(self._file_times)
                        remaining = avg * (total - (i + 1))
                        self.progress_detail.emit(i + 1, total, elapsed, remaining)
                        continue

                    # "place_custom" or "place_default": update stamp positions
                    # on the config this file is actually signed with (may be
                    # a per-file config from doc_configs_by_path, not the
                    # shared self.doc_config)
                    if _mp_action == "place_custom" and _mp_x is not None and _mp_y is not None:
                        for _se in current_doc_config.stamps:
                            _se.stamp_config.placement.override_x = _mp_x
                            _se.stamp_config.placement.override_y = _mp_y
                            _se.stamp_config.placement.page_positions.clear()

                # Converted files (XLSX/DOCX/etc.) always save next to the
                # original source — matches Office "Save as PDF" behavior.
                # Otherwise the signed PDF lands in a global folder and the
                # user has to hunt for it (and the intermediate PDF lives in
                # a temp dir, which compounds the confusion).
                # Empty self.output_dir means "place next to source" — resolved
                # per file so batches spanning multiple subfolders preserve
                # their structure instead of collapsing into the first one.
                source_path, output_path, overwrite_source, output_dir_for_file = (
                    resolve_signing_output_target(
                        pdf_path,
                        output_dir_override,
                        self.original_paths_map,
                        self.overwrite_original,
                    )
                )
                if not overwrite_source:
                    output_path = free_output_path(output_path, used_outputs)
                used_outputs.add(_path_key(output_path))
                # Preparing the destination is where a folder with no write
                # rights shows up first. Fail this one file with a verdict the
                # UI can act on, rather than letting the exception abort the
                # whole batch through the outer handler.
                try:
                    os.makedirs(output_dir_for_file, exist_ok=True)
                    signing_output_path = output_path
                    if overwrite_source:
                        # create_temp_file, not tempfile.mkstemp: mkstemp
                        # retries a refused create 10000 times on Windows and
                        # would freeze the run on an unwritable folder.
                        signing_output_path = create_temp_file(
                            output_dir_for_file,
                            prefix=f".{Path(source_path).stem}.signpdf-",
                            suffix=".pdf",
                        )
                        os.remove(signing_output_path)
                except OSError as prep_error:
                    result = SigningResult(filename=filename)
                    result.success = False
                    result.access_problem = classify_write_error(
                        prep_error, output_dir_for_file
                    )
                    result.error = tr(
                        "output_dir_not_writable",
                        folder=output_dir_for_file,
                        error=prep_error,
                    )
                    result.output_path = ""
                    results.append(result)
                    self.file_done.emit(i + 1, total, filename, repr(result), "")
                    elapsed = time.monotonic() - file_start
                    self._file_times.append(elapsed)
                    avg = sum(self._file_times) / len(self._file_times)
                    remaining = avg * (total - (i + 1))
                    self.progress_detail.emit(i + 1, total, elapsed, remaining)
                    continue
                # Debug: log stamp config for each file
                for _se in current_doc_config.stamps:
                    _sc = _se.stamp_config
                    log.info(
                        f"[WORKER] '{filename}': stamp='{_sc.name}', "
                        f"mode={_sc.placement.mode}, side={_sc.placement.auto_detect.side}, "
                        f"offset_x={_sc.placement.auto_detect.offset_x}, "
                        f"page={_sc.placement.page}, "
                        f"variants={_sc.placement.auto_detect.name_variants[:3] if _sc.placement.auto_detect.name_variants else []}, "
                        f"scale={_sc.scale}"
                    )
                result = self.engine.sign_pdf(
                    pdf_path, signing_output_path, current_doc_config,
                    progress_callback=lambda msg, _i=i: self.progress.emit(_i + 1, total, msg),
                    name_not_found_callback=self._on_name_not_found,
                    name_found_confirm_callback=self._on_name_found_confirm,
                    page_stamped_callback=self._on_page_stamped,
                )
                if overwrite_source:
                    if result.success:
                        if os.path.isfile(signing_output_path):
                            try:
                                replace_original_file(
                                    signing_output_path, output_path
                                )
                            except Exception as replace_error:
                                result.success = False
                                result.access_problem = classify_write_error(
                                    replace_error, output_path
                                )
                                output_path = keep_signed_copy(
                                    signing_output_path, source_path
                                )
                                result.error = tr(
                                    "overwrite_replace_failed",
                                    error=replace_error,
                                    fallback=os.path.basename(output_path),
                                )
                        else:
                            result.success = False
                            result.error = tr("overwrite_missing_output")
                            output_path = ""
                    elif os.path.exists(signing_output_path):
                        try:
                            os.remove(signing_output_path)
                        except OSError:
                            pass
                result.output_path = output_path

                # F10: Auto-verify post-signing (best-effort, quick mode)
                if result.success and os.path.isfile(output_path):
                    try:
                        from ..core.sig_verifier import verify_pdf_signatures
                        vr = verify_pdf_signatures(output_path, quick_mode=True)
                        apply_post_sign_verification(result, vr)
                    except Exception as ve:
                        result.verify_error = str(ve)

                # Check if batch cancelled via name-not-found
                if result.error and result.cancelled:
                    results.append(result)
                    break

                results.append(result)
                self.file_done.emit(i + 1, total, filename, repr(result), output_path)

                # Emit detailed progress with ETA
                elapsed = time.monotonic() - file_start
                self._file_times.append(elapsed)
                avg = sum(self._file_times) / len(self._file_times)
                remaining = avg * (total - (i + 1))
                self.progress_detail.emit(i + 1, total, elapsed, remaining)

            self.finished_all.emit(results)
        except Exception as e:
            self.error.emit(str(e))
