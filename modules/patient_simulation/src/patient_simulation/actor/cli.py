"""Talk to the actor in the terminal: ``uv run chat-patient [briefing.json]``.

Without a path, the first briefing in ``data/briefings/`` is used. The matching case in
``data/cases/`` (same file name) supplies the spoiler-guard terms.

Commands while chatting: ``/state`` shows the encounter state, ``/log`` the turn log,
``/quit`` ends. ``--dry-run`` prints the compiled system prompt without any LLM call.
"""

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from shared import Case, ChatMessage, Role, TokenCounter
from shared.paths import BRIEFINGS_DIR, CASES_DIR

from patient_simulation.actor.compile import compile_briefing, render_system_prompt
from patient_simulation.actor.responder import ActorPatient, guard_terms


def _pick(path: Path | None) -> Path:
    if path:
        return path
    found = sorted(BRIEFINGS_DIR.glob("*.json"))
    if not found:
        raise SystemExit(f"No briefings in {BRIEFINGS_DIR}: run `uv run build-briefings` first, "
                         f"or pass a briefing path.")
    return found[0]


def _forbidden(briefing_path: Path, case_path: Path | None) -> list[str]:
    case_path = case_path or CASES_DIR / briefing_path.name
    if not case_path.exists():
        print(f"[warning] no case at {case_path}: the spoiler guard is off for this chat")
        return []
    return guard_terms(Case.model_validate_json(case_path.read_text()))


async def _chat(actor: ActorPatient) -> None:
    history: list[ChatMessage] = []
    print("Type as the student. /state, /log, /quit.\n")
    while not actor.state.over:
        try:
            text = (await asyncio.to_thread(input, "Student> ")).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/state":
            print(json.dumps(asdict(actor.state), indent=2))
            continue
        if text == "/log":
            print(json.dumps(actor.log()["turns"], indent=2, ensure_ascii=False))
            continue
        history.append(ChatMessage(role=Role.STUDENT, content=text))
        reply = await actor.respond(history)
        history.append(ChatMessage(role=Role.PATIENT, content=reply))
        print(f"Patient> {reply}")
        if actor.turns[-1].errors:
            print(f"  [rule check still failing: {actor.turns[-1].errors}]")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with the simulated patient.")
    parser.add_argument("briefing", type=Path, nargs="?", help="briefing JSON (data/briefings/)")
    parser.add_argument("--case", type=Path, help="matching case JSON, for the spoiler guard")
    parser.add_argument("--model", help="default: ACTOR_MODEL or OPENAI_MODEL")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the system prompt and exit (no LLM call)")
    parser.add_argument("--log", type=Path, help="write the turn log (JSON) here at the end")
    args = parser.parse_args()

    path = _pick(args.briefing)
    briefing = json.loads(path.read_text())
    if args.dry_run:
        compiled = compile_briefing(briefing)
        for w in compiled.warnings:
            print(f"[warning] {w}")
        print(render_system_prompt(compiled))
        print(TokenCounter().summary())
        return

    actor = ActorPatient(briefing, model=args.model,
                         forbidden_terms=_forbidden(path, args.case))
    for w in actor.case.warnings:
        print(f"[warning] {w}")
    print(f"Briefing: {path.name}  |  model: {actor.model}")
    try:
        asyncio.run(_chat(actor))
    finally:
        if args.log:
            args.log.write_text(json.dumps(actor.log(), indent=2, ensure_ascii=False))
            print(f"Turn log written to {args.log}")
        print(actor.tokens.summary())
