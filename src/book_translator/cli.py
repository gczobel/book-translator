"""Command-line interface: init, run, status, approve, waive, unwaive, export and evaluate."""

import argparse
import json
import logging
import os
import sqlite3
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import NoReturn

from book_translator import final_review, workspace
from book_translator.bible import Bible
from book_translator.budget import Budget, CapReachedError, set_cap
from book_translator.chapters import set_limit
from book_translator.claude_code_adapter import (
    DEFAULT_PAUSE_AT,
    BackendUnavailableError,
    ClaudeCodeAdapter,
)
from book_translator.config import (
    DEFAULT_CAP_USD,
    DEFAULT_FIDELITY_RETRIES,
    PROVIDER_KEYS,
    STAGE_MODELS,
    VARIETIES,
)
from book_translator.epub import EpubError, open_epub
from book_translator.epubcheck import EpubcheckNotFoundError
from book_translator.estimate import estimate
from book_translator.evaluate import REPORT_MD, EvaluateError, evaluate
from book_translator.evaluate.comet import CometError, CometScorer, UvCometScorer
from book_translator.evaluate.embed import Embedder, EmbeddingsUnavailableError, LaBSEEmbedder
from book_translator.export import (
    EPL_REPORT_NAME,
    REPORT_NAME,
    EplStyleError,
    ExportError,
    ValidationFailedError,
    export,
)
from book_translator.fonts import FontCoverageError
from book_translator.frontends import offline_html  # noqa: F401  (shows the cards as a page)
from book_translator.gates import (
    REVIEW_LEVELS,
    GateError,
    approve_waiting_gate,
    review_level,
    set_review,
)
from book_translator.inline import InlineCodeError
from book_translator.interview import defaults, interview
from book_translator.llm import (
    LLM,
    Adapter,
    InvalidOutputError,
    LLMRequest,
    ModelRefusedError,
    RawAnswer,
)
from book_translator.overrides import Overrides, OverridesError, load_overrides, write_overrides
from book_translator.progress import Progress
from book_translator.progress import logger as progress_logger
from book_translator.pydantic_ai_adapter import PydanticAIAdapter
from book_translator.qa import WaiverError, print_report, run_qa, unwaive, waive
from book_translator.reference import ROLES, ReferenceFileError, add_reference
from book_translator.reference import stored as reference_setting
from book_translator.report import REPORT_NAME as BOOK_REPORT_NAME
from book_translator.review import ReviewError
from book_translator.run import run
from book_translator.search import Search, WikiSearch
from book_translator.status import read_status, render
from book_translator.structure import Book


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="book-translator")
    sub = parser.add_subparsers(dest="command")
    init = sub.add_parser("init", help="create a workspace for a book and show the estimate")
    init.add_argument("epub", type=Path)
    init.add_argument(
        "--variety", choices=VARIETIES, help="target Spanish variety (required unless asking)"
    )
    init.add_argument(
        "--interview",
        action="store_true",
        help="ask a few questions about the book (variety, banned words, key terms, register)",
    )
    init.add_argument(
        "--yes",
        action="store_true",
        help="take the default for every question without asking (variety: neutral)",
    )
    init.add_argument("--target", default="es", help="target language (default: es)")
    init.add_argument("--cap", type=float, default=DEFAULT_CAP_USD, help="spending cap in USD")
    init.add_argument("--workspace", type=Path, help="workspace folder (default: ./<epub name>)")
    init.add_argument(
        "--evaluation",
        action="store_true",
        help="evaluation run: no established-terminology lookups (ADR 0004)",
    )
    init.add_argument(
        "--skip-analysis-gate",
        action="store_true",
        help="unattended run: accept every recommendation instead of stopping for review",
    )
    init.add_argument(
        "--fidelity-retries",
        type=int,
        default=DEFAULT_FIDELITY_RETRIES,
        help="times to correct and re-check a scene the polish made drift (default: 2)",
    )
    init.add_argument(
        "--qa-length-band",
        type=float,
        nargs=2,
        metavar=("MIN", "MAX"),
        help="QA: allowed target/source length ratio per block (default: 0.5 2.0)",
    )
    run_cmd = sub.add_parser("run", help="advance the book through its stages (resumable)")
    run_cmd.add_argument("workspace", type=Path)
    run_cmd.add_argument("--cap", type=float, help="set a new spending cap in USD before running")
    run_cmd.add_argument(
        "--quiet", action="store_true", help="do not print progress lines on stderr"
    )
    run_cmd.add_argument(
        "--review",
        choices=REVIEW_LEVELS,
        help="none: take the recommended answer at every review gate and never stop; key and full"
        " stop at the gates (default: the level already set, else key)",
    )
    run_cmd.add_argument(
        "--until-chapter",
        type=int,
        metavar="N",
        help="translate only chapters 1..N now (the analysis still covers the whole book);"
        " run again with a larger N to continue; export waits until every chapter is done",
    )
    run_cmd.add_argument(
        "--reference",
        type=Path,
        help="a Spanish text (EPUB or plain text) whose voice the translation should match",
    )
    run_cmd.add_argument(
        "--reference-original",
        type=Path,
        help="the English original of the reference, for term-by-term matching (series role)",
    )
    run_cmd.add_argument(
        "--role",
        action="append",
        choices=ROLES,
        help="what the reference is for (tone: its voice only; never its sentences)",
    )
    run_cmd.add_argument(
        "--pause-at",
        type=float,
        default=DEFAULT_PAUSE_AT,
        metavar="PERCENT",
        help="claude-code backend: stop the run when the plan's 5-hour window reaches this percent,"
        f" read from the claude-powernap plugin (default {DEFAULT_PAUSE_AT:g}; 0 turns it off)",
    )
    run_cmd.add_argument(
        "--wait",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="when the plan window pauses the run, wait for its reset and carry on"
        " (default: on with --review none, off otherwise)",
    )
    run_cmd.add_argument(
        "--backend",
        choices=("api", "claude-code"),
        default="api",
        help="api: Anthropic API key (default); claude-code: the signed-in `claude` CLI, billed to"
        " your Claude plan (personal use only; a plan limit stops the run, which resumes later)",
    )
    status_cmd = sub.add_parser("status", help="show the stage, progress and spend of a workspace")
    status_cmd.add_argument("workspace", type=Path)
    approve_cmd = sub.add_parser("approve", help="approve the waiting review gate")
    approve_cmd.add_argument("workspace", type=Path)
    approve_cmd.add_argument(
        "--choices",
        type=Path,
        help="JSON file {card id: choice}; open cards also accept free text",
    )
    waive_cmd = sub.add_parser(
        "waive", help="accept QA findings you have looked at, so they stop blocking the build"
    )
    waive_cmd.add_argument("workspace", type=Path)
    waive_cmd.add_argument("check", help="the check that reported them, e.g. numbers")
    waive_cmd.add_argument("blocks", nargs="+", help="the block ids to accept it for")
    waive_cmd.add_argument("--reason", default="", help="why it is fine (kept in the report)")
    unwaive_cmd = sub.add_parser(
        "unwaive", help="take back a waiver, so the finding blocks the build again"
    )
    unwaive_cmd.add_argument("workspace", type=Path)
    unwaive_cmd.add_argument("check", help="the check the finding was waived for")
    unwaive_cmd.add_argument("blocks", nargs="+", help="the block ids to reopen it for")
    final_cmd = sub.add_parser(
        "final-review",
        help="group what still needs a person into cards, each finding with a suggested fix",
    )
    final_cmd.add_argument("workspace", type=Path)
    final_cmd.add_argument("--backend", choices=("api", "claude-code"), default="api")
    final_cmd.add_argument("--pause-at", type=float, default=DEFAULT_PAUSE_AT, metavar="PERCENT")
    finish_cmd = sub.add_parser(
        "finish", help="apply the answers of the final review (accept, fix, rule) and re-check"
    )
    finish_cmd.add_argument("workspace", type=Path)
    finish_cmd.add_argument("--choices", type=Path, required=True, help="JSON of item id to answer")
    export_cmd = sub.add_parser("export", help="build the translated EPUB and validate it")
    export_cmd.add_argument("workspace", type=Path)
    evaluate_cmd = sub.add_parser(
        "evaluate", help="compare the exported EPUB with a reference translation"
    )
    evaluate_cmd.add_argument("workspace", type=Path)
    evaluate_cmd.add_argument("--reference", type=Path, required=True, help="reference EPUB")
    evaluate_cmd.add_argument(
        "--comet",
        action="store_true",
        help="also score with COMET (local only: started through uv; downloads a ~2 GB model)",
    )
    evaluate_cmd.add_argument(
        "--judge", action="store_true", help="LLM judge: errors by type and severity per scene"
    )
    evaluate_cmd.add_argument(
        "--diagnose", action="store_true", help="LLM diagnosis: likely causes and suggested fixes"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    adapter: Adapter | None = None,
    search: Search | None = None,
    embedder: Embedder | None = None,
    comet: CometScorer | None = None,
) -> None:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "init":
        _init(args)
    elif args.command == "run":
        if not (args.workspace / workspace.DB_NAME).is_file():
            sys.exit(f"error: not a workspace: {args.workspace}")
        if adapter is None:
            adapter = _production_adapter(args.backend, args.pause_at)
            if search is None:
                search = WikiSearch()
        if args.cap is not None:
            set_cap(args.workspace / workspace.DB_NAME, args.cap)
        if args.until_chapter is not None:
            if args.until_chapter < 1:
                sys.exit("error: --until-chapter must be 1 or more")
            set_limit(args.workspace / workspace.DB_NAME, args.until_chapter)
        if args.review is not None:
            set_review(args.workspace / workspace.DB_NAME, args.review)
        if args.reference is not None:
            _add_reference(args)
        try:
            load_overrides(args.workspace)
        except OverridesError as exc:
            sys.exit(f"error: {exc}")
        _log_to(args.workspace)
        waiting = _waits(args)
        try:
            while True:
                try:
                    with workspace.locked(args.workspace):  # not held while it sleeps
                        run(args.workspace, adapter, search, Progress(None, quiet=args.quiet))
                    break
                except BackendUnavailableError as exc:
                    if not (waiting and exc.resume_at):
                        raise
                    _wait_for(exc.resume_at)
        except workspace.WorkspaceBusyError as exc:
            _stop(f"error: {exc}; wait for it to finish, or stop it, then run again")
        except CapReachedError as exc:
            _stop(f"stopped: {exc}")
        except InvalidOutputError as exc:
            _stop(_invalid_message(exc, args.workspace))
        except ModelRefusedError as exc:
            _stop(_refused_message(exc, args.workspace))
        except BackendUnavailableError as exc:
            _stop(f"stopped: {exc}; nothing is lost, run again to resume")
        except OverridesError as exc:
            _stop(f"error: {exc}")
        print_report(args.workspace)
    elif args.command == "approve":
        _approve(args.workspace, args.choices)
    elif args.command == "final-review":
        _final_review(args, adapter)
    elif args.command == "finish":
        _finish(args)
    elif args.command == "waive":
        _waive(args)
    elif args.command == "unwaive":
        _unwaive(args)
    elif args.command == "export":
        _export(args.workspace, embedder)
    elif args.command == "evaluate":
        _evaluate(args, adapter, embedder or LaBSEEmbedder(), comet)
    elif args.command == "status":
        if not (args.workspace / workspace.DB_NAME).is_file():
            sys.exit(f"error: not a workspace: {args.workspace}")
        print(render(read_status(args.workspace), args.workspace))
    else:
        parser.print_help()


def _refused_message(exc: ModelRefusedError, path: Path) -> str:
    """A short account of a refusal: where, the provider's words, what was kept, how to go on."""
    detail = " ".join(exc.detail.split())
    if len(detail) > 600:
        detail = detail[:600] + "..."
    where = f" (stage {exc.stage})" if exc.stage else ""
    saved = f"The refusal is saved in {exc.log}." if exc.log else "The refusal could not be saved."
    return (
        f"error: the model refused the request after {exc.attempts} attempt(s){where}: "
        f"{detail}\n{saved}\n"
        "Refusals can be false positives, so trying again may pass.\n"
        f"Work done so far is kept; resume with: book-translator run {path}"
    )


def _invalid_message(exc: InvalidOutputError, path: Path) -> str:
    """A short account of an answer that stayed invalid: where, why, what was kept, how to go on."""
    detail = " ".join(exc.detail.split())
    if len(detail) > 600:
        detail = detail[:600] + "..."
    where = f" (stage {exc.stage})" if exc.stage else ""
    saved = (
        f"The model's last answer is saved in {exc.log}."
        if exc.log
        else "The model's last answer could not be saved."
    )
    return (
        f"error: the model's answer failed validation after {exc.attempts} attempt(s){where}: "
        f"{detail}\n{saved}\n"
        f"Work done so far is kept; resume with: book-translator run {path}"
    )


def _final_review(args: argparse.Namespace, adapter: Adapter | None) -> None:
    ws = args.workspace
    if not (ws / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {ws}")
    adapter = adapter or _production_adapter(args.backend, args.pause_at)
    db = sqlite3.connect(ws / workspace.DB_NAME)
    try:
        budget = Budget(ws / workspace.DB_NAME)
        llm = LLM(adapter, ws / workspace.DB_NAME, budget=budget)
        bible = Bible.model_validate_json(db.execute("select result from bible").fetchone()[0])
        cards = final_review.build(
            db, llm, bible, STAGE_MODELS["final_review"], open_epub(ws / workspace.SOURCE_NAME)
        )
    except BackendUnavailableError as exc:
        sys.exit(f"stopped: {exc}; nothing is lost, run again to resume")
    finally:
        db.close()
    path = final_review.write(ws, cards)
    count = sum(len(c["items"]) for c in cards)
    print(f"{count} finding(s) in {len(cards)} card(s): {path}")


def _finish(args: argparse.Namespace) -> None:
    ws = args.workspace
    if not (ws / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {ws}")
    db = sqlite3.connect(ws / workspace.DB_NAME)
    try:
        choices = json.loads(args.choices.read_text(encoding="utf-8"))
        for line in final_review.apply(db, ws, choices):
            print(line)
        if not choices:
            sys.exit("nothing to apply: the choices file is empty")
        bible = Bible.model_validate_json(db.execute("select result from bible").fetchone()[0])
        left = run_qa(db, open_epub(ws / workspace.SOURCE_NAME), bible)
    except (final_review.ReviewError, WaiverError, json.JSONDecodeError) as exc:
        sys.exit(f"error: {exc}")
    finally:
        db.close()
    print(f"{len(left)} finding(s) still open after the re-check.")


def _waive(args: argparse.Namespace) -> None:
    if not (args.workspace / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {args.workspace}")
    db = sqlite3.connect(args.workspace / workspace.DB_NAME)
    try:
        count = waive(db, args.check, args.blocks, args.reason)
    except WaiverError as exc:
        sys.exit(f"error: {exc}")
    finally:
        db.close()
    print(
        f"{count} finding(s) accepted. They stay in the report; they come back if the block's"
        " text changes. Run book-translator run to re-check."
    )


def _unwaive(args: argparse.Namespace) -> None:
    if not (args.workspace / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {args.workspace}")
    db = sqlite3.connect(args.workspace / workspace.DB_NAME)
    try:
        count = unwaive(db, args.check, args.blocks)
    except WaiverError as exc:
        sys.exit(f"error: {exc}")
    finally:
        db.close()
    print(f"{count} finding(s) reopened. They block the build until fixed or waived again.")


def _export(path: Path, embedder: Embedder | None = None) -> None:
    if not (path / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {path}")
    try:
        out = export(path)
    except ValidationFailedError as exc:
        print(exc.report, end="")
        sys.exit("error: epubcheck failed; the report is in " + str(path / REPORT_NAME))
    except EplStyleError as exc:
        print(exc.report, end="")
        sys.exit(
            "error: the ePubLibre style check found errors. Fix each one in the text (or the "
            f"stage that wrote it) and export again; the full report is in {path / EPL_REPORT_NAME}"
        )
    except (
        ExportError,
        EpubcheckNotFoundError,
        FontCoverageError,
        InlineCodeError,
        EpubError,
        OSError,
    ) as exc:
        sys.exit(f"error: {exc}")
    epl = (path / EPL_REPORT_NAME).read_text(encoding="utf-8").strip().splitlines()[-1]
    print(
        f"Exported: {out}\nepubcheck report: {path / REPORT_NAME}\n"
        f"ePubLibre style report: {path / EPL_REPORT_NAME} ({epl})\n"
        f"Translation report: {path / BOOK_REPORT_NAME}"
    )
    _check_against_reference(path, embedder)


def _check_against_reference(path: Path, embedder: Embedder | None) -> None:
    """The `check` role: compare the finished book with the reference translation."""
    db = sqlite3.connect(path / workspace.DB_NAME)
    try:
        ref = reference_setting(db)
    finally:
        db.close()
    if ref is None or "check" not in ref["roles"]:  # type: ignore[operator]
        return
    try:
        out = evaluate(path, path / "reference" / str(ref["file"]), embedder or LaBSEEmbedder())
    except (EvaluateError, EmbeddingsUnavailableError) as exc:
        print(f"Comparison with the reference skipped: {exc}")
        return
    print(f"Comparison with the reference: {out.with_suffix('.md')}")


def _evaluate(
    args: argparse.Namespace,
    adapter: Adapter | None,
    embedder: Embedder,
    comet: CometScorer | None = None,
) -> None:
    path: Path = args.workspace
    if not (path / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {path}")
    if (args.judge or args.diagnose) and adapter is None:
        adapter = _production_adapter()
    try:
        out = evaluate(
            path,
            args.reference,
            embedder,
            adapter=adapter,
            judge=args.judge,
            diagnose=args.diagnose,
            comet=(comet or UvCometScorer()) if args.comet else None,
        )
    except (EvaluateError, EmbeddingsUnavailableError, CometError) as exc:
        sys.exit(f"error: {exc}")
    except CapReachedError as exc:
        sys.exit(f"stopped: {exc}")
    except InvalidOutputError as exc:
        sys.exit(_invalid_message(exc, path))
    except ModelRefusedError as exc:
        sys.exit(_refused_message(exc, path))
    if not json.loads(out.read_text())["evaluation_mode"]:
        print(
            "warning: this workspace was not initialised with `init --evaluation`, so"
            " established-terminology lookups may have used the web; scores may be inflated",
            file=sys.stderr,
        )
    print(f"Quality report: {out}\nReadable copy: {path / REPORT_MD}")


class _ProductionAdapter:
    """The pydantic-ai adapter, built on the first model call: a run that has nothing left for
    the model to do needs no key."""

    def __init__(self) -> None:
        self._adapter: Adapter | None = None

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if self._adapter is None:
            providers = sorted({model.split(":", 1)[0] for model in STAGE_MODELS.values()})
            missing = [PROVIDER_KEYS[p] for p in providers if not os.environ.get(PROVIDER_KEYS[p])]
            if missing:
                sys.exit(f"error: set {', '.join(missing)} in the environment to call the LLM")
            self._adapter = PydanticAIAdapter()
        return self._adapter.complete(request, key, attempt)


def _log_to(path: Path) -> None:
    """Send the run's progress lines to `logs/run.log` in the workspace, with a time on each."""
    log = path / "logs" / "run.log"
    log.parent.mkdir(exist_ok=True)
    for old in list(progress_logger.handlers):  # one handler, however often `main` is called
        progress_logger.removeHandler(old)
        old.close()
    handler = logging.FileHandler(log, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    progress_logger.addHandler(handler)
    progress_logger.setLevel(logging.INFO)
    progress_logger.propagate = False


def _stop(message: str) -> NoReturn:
    """End the run with a message on the terminal, and in the log."""
    progress_logger.info(message)
    sys.exit(message)


_WAIT_BUFFER = 120  # seconds past the reset, so the new window is surely open
_NAP = 60
_sleep = time.sleep


def _waits(args: argparse.Namespace) -> bool:
    """Whether a pause should be waited out: the flag, else on for a hands-off run."""
    if args.wait is not None:
        return bool(args.wait)
    db = sqlite3.connect(args.workspace / workspace.DB_NAME)
    try:
        return review_level(db) == "none"
    finally:
        db.close()


def _wait_for(resume_at: float) -> None:
    """Sleep in short naps until the plan window has reset, saying when the run goes on."""
    until = max(resume_at, time.time()) + _WAIT_BUFFER
    clock = datetime.fromtimestamp(until).astimezone().strftime("%H:%M")
    line = f"[wait] the plan window is full; waiting until {clock} to carry on"
    progress_logger.info(line)
    print(line, flush=True)
    left = until - time.time()  # a run that wakes early just pauses and waits again
    while left > 0:
        _sleep(min(_NAP, left))
        left -= _NAP


def _production_adapter(backend: str = "api", pause_at: float = DEFAULT_PAUSE_AT) -> Adapter:
    if backend == "claude-code":
        return ClaudeCodeAdapter(pause_at=pause_at)
    return _ProductionAdapter()


def _init(args: argparse.Namespace) -> None:
    epub: Path = args.epub
    try:
        book = open_epub(epub).book()
    except Exception as exc:  # any unreadable or malformed file
        sys.exit(f"error: cannot read {epub} as an EPUB: {exc}")
    path: Path = args.workspace or Path(epub.stem)
    overrides: Overrides | None = None
    if args.interview and not args.yes:
        variety, overrides = interview(input, args.variety)
    elif args.yes:
        variety = args.variety or defaults()[0]
    elif args.variety:
        variety = args.variety
    else:
        _parser().error("--variety is required (or use --interview to be asked, or --yes)")
    settings = {"variety": variety, "target": args.target, "cap_usd": f"{args.cap:.2f}"}
    settings["fidelity_retries"] = str(max(args.fidelity_retries, 0))
    if args.qa_length_band:
        settings["qa_length_band"] = ",".join(str(v) for v in args.qa_length_band)
    if args.evaluation:
        settings["evaluation"] = "1"
    if args.skip_analysis_gate:
        settings["skip_analysis_gate"] = "1"
    try:
        workspace.create(path, epub, settings)
    except workspace.WorkspaceError as exc:
        sys.exit(f"error: {exc}")
    if overrides is not None and overrides != Overrides():
        write_overrides(path, overrides)
    print(f"Workspace: {path}")
    _print_structure(book)
    _print_estimate(book, args.cap)
    print("No LLM has been called.")


def _print_estimate(book: Book, cap: float) -> None:
    est = estimate(book)
    print(f"Estimated cost: ${est.cost_usd:.2f} for {est.words} words (cap ${cap:.2f})")
    for stage, cost in est.by_stage.items():
        print(f"  {stage}: ${cost:.2f}")
    print(
        f"  one clean pass ${est.base_usd:.2f}"
        f" + {est.margin:.0%} margin for retries = ${est.cost_usd:.2f}"
    )
    if cap < est.cost_usd:
        print(
            f"Warning: the cap (${cap:.2f}) is below the estimate (${est.cost_usd:.2f});"
            " the run may stop before it finishes. Raise it with `run --cap`."
        )


def _print_structure(book: Book) -> None:
    print(f"Structure: {len(book.chapters)} chapters")
    for i, chapter in enumerate(book.chapters, 1):
        words = sum(len(b.text.split()) for s in chapter.scenes for b in s.blocks)
        print(
            f"  {i}. {chapter.title or '(untitled)'}: {len(chapter.scenes)} scenes, {words} words"
        )
    for label, parts in (("Front matter", book.front), ("Back matter", book.back)):
        if parts:
            print(f"{label}: " + ", ".join(p.kind for p in parts))


def _add_reference(args: argparse.Namespace) -> None:
    if not args.role:
        sys.exit("error: --reference needs --role (tone)")
    db = sqlite3.connect(args.workspace / workspace.DB_NAME)
    try:
        add_reference(
            args.workspace,
            db,
            args.reference,
            sorted(set(args.role)),
            args.reference_original,
        )
    except ReferenceFileError as exc:
        sys.exit(f"error: {exc}")
    finally:
        db.close()


def _approve(path: Path, choices: Path | None = None) -> None:
    if not (path / workspace.DB_NAME).is_file():
        sys.exit(f"error: not a workspace: {path}")
    try:
        approve_waiting_gate(path, choices)
    except (GateError, ReviewError, OverridesError) as exc:
        sys.exit(f"error: {exc}")
    print(f"Approved. Next: book-translator run {path}")
