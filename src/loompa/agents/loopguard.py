"""Loop discipline for tool-using agents (Fase 7, item 7.11).

Measured in `contas` (Sprint 1): the Worker spent most of its rounds reading. Tasks ran dozens of
`read_file`/`search`/`list_dir` calls in a row without a single edit, and one fix pass ran the same
test suite thirty times with nothing changed in between (each run ~30 s, each round re-sending
the whole history). The guard answers those in code, never by asking the model to behave:

* a read or a run repeated while nothing changed in the tree (`ACI.version`) is answered from
  memory: a read whose result is still verbatim in the history points back at it, a run repeats
  its previous result without running the command again;
* a long streak of reads with no change gets a note appended to the tool result, asking for the
  diagnosis and the edit (or `blocked`) instead of more exploring;
* lookups with no write since the task began, or since its last write, past `write_budget`
  (runs in between do not count as progress) get a note to write now with what was read
  (ADR-0064 §3: tamagotchi S-073, SP-022, ran 62 + 35 minutes and 30 reads without one edit);
* a write tool that keeps failing gets a hint to switch to another way of editing;
* with `repeat_limit`, the task stops once that many lookups were answered from memory since the
  tree last changed (Fase 8.5): the model is going in circles, and `contas` S-031 T5 went on for
  53 calls and 35 minutes until the tool-call limit. `summary()` is its diagnosis.

Notes ride on the tool result instead of a new user turn: every provider accepts that shape.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from loompa import cuts
from loompa.aci import ACI
from loompa.aci.tools import ToolResult
from loompa.agents.toolbox import LOOKUP_TOOLS, PRUNED, RUN_TOOLS, WRITE_TOOLS
from loompa.llm import Message

REPEAT_PREFIX = "[repeated]"
REREAD_LIMIT = 3  # from the third re-read of a pruned, unchanged result it counts as a repeat
REREAD_NOTE = (
    "You have now read this same unchanged content {n} times in this task: it keeps leaving "
    "your context because you read more than fits. Stop exploring. Write the change with what "
    "you know now (edit the smallest part you are sure of), or call `blocked` saying what is "
    "missing."
)

EXPLORE_NUDGES_TO_STOP = 3  # ignored explore nudges in a row that end the task as a loop
EXPLORE_NUDGE = (
    "[guidance] You made {n} lookups in a row without changing anything. What you read is in "
    "your history: stop exploring. State in one sentence the cause or what you will change, and "
    "make the change now; if you lack information only a person can give, call `blocked`."
)

# Checking without changing: reads, diffs and test runs that never lead to an edit. The explore
# count above starts over at every test run, so SF-038B's task 5 (SP-032) read, diffed and ran
# tests 38 times in a pass with no edit, and the call limit ended it. Counted once a pass has run
# the tests, since every call that is not a write.
STALL_NOTE_AT = 12
STALL_STOP_AT = 24
# with every test green and nothing written since, a pass that keeps looking is done looking:
# app-batucada SF-004 (21/11) had its tests green and spent an hour more in Vite's source, each
# call several minutes of reasoning, so 24 calls were hours
GREEN_STOP_AT = 6
_GREEN = re.compile(r"\bPASS\b")
_RED = re.compile(r"\bFAIL|\berror\b", re.I)
STALL_NOTE = (
    "[guidance] {n} calls since your last change, checking and running tests without editing. "
    "If the task is complete, call `done` now; failures left only in tests a later task writes "
    "or adapts are not a reason to wait: name them in the summary. If something is wrong, make "
    "the change now. If you cannot go on, call `blocked` and say why."
)

WRITE_NOW = (
    "[guidance] {n} lookups in this task and no change written yet. Write the change now with "
    "what you have read: edit the smallest part you are sure of. If something is missing, call "
    "`blocked` and say what."
)

# two WRITE_NOW notes ignored with nothing written: SF-027's Worker (SP-023) read on through five
# of them twice, 30 lookups each time, until the loop stop ended the task
LOOKUPS_CLOSED = (
    "[guidance] Lookups are closed for this task: {n} lookups since its last change. Write the "
    "change now with what is in your history, or call `blocked` and say what is missing."
)

WRITE_FAIL_HINT = {
    "apply_patch": (
        "[guidance] apply_patch failed {n} times in a row. Read the current lines with read_file "
        "and use edit_file with an exact snippet, or write_file to rewrite a small file."
    ),
    "edit_file": (
        "[guidance] edit_file failed {n} times in a row. Read the lines again with read_file and "
        "copy `old` exactly as it is, with one more line of context."
    ),
}
GENERIC_FAIL_HINT = (
    "[guidance] {tool} failed {n} times in a row: read the error again and change approach."
)


# `path [first-last of total]`, the header of every `read_file` result
_WINDOW = re.compile(r"\[(\d+)-(\d+) of \d+\]\n")


@dataclass
class _Read:
    """A `read_file` result: which lines of which content, and the message that holds it."""

    sha: int
    first: int
    last: int
    outline: bool
    output: str
    message: Message | None
    at: int


def intact(message: Message | None, output: str) -> bool:
    """The whole result is still verbatim in the history: not pruned, not cut to the result
    limit. Only then may a lookup be answered by pointing back at it."""
    return message is not None and message.content.startswith(output)


@dataclass
class _Seen:
    version: int
    output: str
    message: Message | None
    at: int  # the call number it was made at


def call_key(name: str, args: dict[str, Any]) -> str:
    return name + json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)


def short_call(name: str, args: dict[str, Any]) -> str:
    """`read_file path=src/app.py`: how a repeated call is named in a diagnosis."""
    shown = " ".join(f"{k}={str(v)[:60]}" for k, v in args.items() if k not in ("content", "new"))
    return f"{name} {shown}".strip()


class LoopGuard:
    def __init__(
        self,
        aci: ACI | None,
        *,
        explore_nudge: int = 0,
        repeat_limit: int = 0,
        write_budget: int = 0,
    ):
        self.aci = aci
        self.explore_nudge = explore_nudge
        self.write_budget = write_budget  # 0 = no note
        self.since_write = 0  # lookups since the task began or last wrote
        self.writes = 0  # writes that succeeded
        self.read_paths: list[str] = []  # what it read, for the next attempt's diagnosis
        self.repeat_limit = repeat_limit  # 0 = never stop the task
        self.calls = 0
        self.repeats = 0
        self.nudges = 0
        self.reads_in_a_row = 0
        self.checked = False  # the pass ran the tests: from then on, calls without an edit count
        self.unchanged = 0  # calls since the last write, once `checked`
        self.green = False  # the last test run passed and nothing was written since
        self.streak = 0  # lookups answered from memory since the tree last changed
        self.repeated: Counter[str] = Counter()
        self._fails: dict[str, int] = {}
        self._seen: dict[str, _Seen] = {}
        self._version_seen = self._version
        # re-reads of a lookup whose result was pruned, with nothing changed (per call key)
        self._rereads: Counter[str] = Counter()
        self._reads: dict[str, list[_Read]] = {}  # read_file results, by file
        # reads the history compaction took away, granted again once each (see `_lost_read`)
        self._regranted: set[tuple[str, int]] = set()  # (file, content hash)
        self._free = False  # the call `before` let through is one of those: not a lookup
        # files whose whole text the prompt carries: path -> (content hash, where it is)
        self._preloaded: dict[str, tuple[int, str]] = {}
        self._pointed: Counter[str] = Counter()

    # the stall counts too (21/11): a resume restarted them, and SF-004's pass, green before the
    # pause, went on searching with the green-test stop out of reach
    COUNTS = (
        "since_write", "reads_in_a_row", "writes", "nudges", "repeats", "unchanged", "checked",
        "green",
    )  # fmt: skip

    def counts(self) -> dict[str, int]:
        """What the guard has counted, kept when a pass is paused (`resume`)."""
        return {k: int(getattr(self, k)) for k in self.COUNTS}

    def resume(self, counts: dict[str, Any] | None) -> None:
        """A paused pass goes on with the counts it had: a fresh guard on every resume let SF-060's
        task 3 (SP-040) read for two hours with no write, the line paused and resumed four times
        and the lookups never reached the limit that closes them."""
        for k in self.COUNTS:
            if isinstance((counts or {}).get(k), int):
                setattr(self, k, int(counts[k]))

    def preload(self, path: str, where: str) -> str | None:
        """Note that the prompt carries `path` whole, under `where`; a read of it is answered
        with a pointer while the file is unchanged. Returns the text to put in the prompt (read
        at the same moment as its hash), or None when it is not a readable file. The caller
        must put that text whole in a message that is never pruned or cut."""
        if self.aci is None:
            return None
        fp = self.aci.fingerprint(path)
        if fp is None:
            return None
        rel, sha = fp
        try:
            raw = (self.aci.root / rel).read_bytes()
        except OSError:
            return None
        if hash(raw) != sha:  # changed between the two reads: do not promise anything
            return None
        self._preloaded[rel] = (sha, where)
        self.aci.mark_read(rel)  # its text is in the prompt: editing it needs no read first
        return raw.decode("utf-8", errors="replace")

    def _from_context(self, args: dict[str, Any]) -> ToolResult | None:
        """A `read_file` whose lines are in the model's context, unchanged and whole: in the
        prompt, or in an earlier result that is still verbatim in the history. Any write to
        another file does not make it stale; a change to this file does."""
        if self.aci is None:
            return None
        path = str(args.get("path") or "")
        fp = self.aci.fingerprint(path)
        if fp is None:
            return None
        rel, sha = fp
        pre = self._preloaded.get(rel)
        if pre is not None and pre[0] == sha:
            self.aci.mark_read(rel)
            self._pointed[rel] += 1
            if self._pointed[rel] > 1:
                self._count_repeat("read_file", args)
            return ToolResult(
                True,
                f"{REPEAT_PREFIX} The whole current text of {rel} is already in your prompt, "
                f"under {pre[1]}, and the file has not changed since. Use it: you may edit the "
                "file without reading it again.",
            )
        try:
            first, last, wants_outline = self.aci.read_window(
                path, args.get("start") or 1, args.get("lines")
            )
        except Exception:  # noqa: BLE001 - a bad range is the tool's error to report
            return None
        for r in reversed(self._reads.get(rel, [])):
            if (
                r.sha == sha
                and r.first <= first
                and last <= r.last
                and (r.outline or not wants_outline)
                and intact(r.message, r.output)
            ):
                self.aci.mark_read(rel)
                self._count_repeat("read_file", args)
                ago = self.calls + 1 - r.at
                return ToolResult(
                    True,
                    f"{REPEAT_PREFIX} Lines {first}-{last} of {rel} have not changed since you "
                    f"read lines {r.first}-{r.last} {ago} call(s) ago, and that result is still "
                    "above in your history, whole. Use it.",
                )
        return None

    def adopt(self, messages: list[Message]) -> int:
        """A conversation carried on from an earlier task (ADR-0085, `chain`): its reads that are
        still whole in the history and match the file as it is now count as read here, so a
        repeat is answered from the history and the file may be edited without a read; a file it
        wrote whole and that still has that text may be edited too. A read of a file that changed
        since, or that a compaction pruned, does not. Returns how many reads it adopted."""
        if self.aci is None:
            return 0
        calls = {c.id: c for m in messages for c in m.tool_calls}
        adopted = 0
        # a file the conversation wrote whole and that is still that text is known as well: a
        # task's follow-up that goes on in its conversation re-read the test file it had just
        # written before it could cut it (the read-before-write rule)
        for call in calls.values():
            args = call.arguments if isinstance(call.arguments, dict) else {}
            if call.name != "write_file" or not isinstance(args.get("content"), str):
                continue
            fp = self.aci.fingerprint(str(args.get("path") or ""))
            try:
                same = fp is not None and (self.aci.root / fp[0]).read_text(encoding="utf-8") == args["content"]
            except (OSError, UnicodeDecodeError):
                same = False
            if same:
                self.aci.mark_read(fp[0])
        for m in messages:
            call = calls.get(m.tool_call_id or "") if m.role == "tool" else None
            if call is None or call.name != "read_file" or m.content.startswith(PRUNED):
                continue
            args = call.arguments if isinstance(call.arguments, dict) else {}
            path = str(args.get("path") or "")
            fp = self.aci.fingerprint(path)
            if fp is None:
                continue
            try:
                now = self.aci.read_now(path, args.get("start") or 1, args.get("lines"))
            except Exception:  # noqa: BLE001 - a read that no longer works is just not adopted
                continue
            if not m.content.startswith(now):
                continue  # the file changed since, or the result was cut: it is read again
            self._record_read(args, now, m)
            self.aci.mark_read(fp[0])
            adopted += 1
        return adopted

    def _record_read(self, args: dict[str, Any], output: str, message: Message | None) -> None:
        m = _WINDOW.search(output)
        fp = self.aci.fingerprint(str(args.get("path") or "")) if self.aci is not None else None
        if m is None or fp is None:
            return
        rel, sha = fp
        self._reads.setdefault(rel, []).append(
            _Read(
                sha,
                int(m.group(1)),
                int(m.group(2)),
                output.startswith("Outline of"),
                output,
                message,
                self.calls,
            )
        )

    @property
    def _version(self) -> int:
        return self.aci.version if self.aci is not None else 0

    def before(self, name: str, args: dict[str, Any]) -> ToolResult | None:
        """A result to use instead of running the tool, when running it would change nothing,
        or when the task has read past two write notes since its last write: S-112's Worker
        (SP-024) wrote twice, then read 45 times through nine notes, because only a task with no
        write at all was stopped."""
        if name not in LOOKUP_TOOLS and name not in RUN_TOOLS:
            return None
        if name == "read_file" and (hit := self._from_context(args)) is not None:
            return hit
        # the factory took the text away (history compaction) and the file did not change:
        # reading it again is not exploring. SF-038 (SP-031): the compaction removed four files'
        # text, then the closed lookups refused to read them again, and the Worker asked the
        # founder a technical question
        self._free = name == "read_file" and self._lost_read(args)
        if (
            name in LOOKUP_TOOLS
            and not self._free
            and self.write_budget
            and self.since_write >= 2 * self.write_budget
        ):
            return ToolResult(False, LOOKUPS_CLOSED.format(n=self.since_write))
        prev = self._seen.get(call_key(name, args))
        if prev is None or prev.version != self._version:
            return None
        ago = self.calls + 1 - prev.at
        if name in RUN_TOOLS:
            self._count_repeat(name, args)
            return ToolResult(
                True,
                f"{REPEAT_PREFIX} Nothing in the code changed since you ran this {ago} call(s) "
                f"ago, so the result is the same:\n{cuts.cut(prev.output, 2000)}\n"
                "Change the code before running it again, or call `done`/`blocked`.",
            )
        # a read was checked against the file's own content above; the tree version misses a
        # change made outside the tools (a formatter, a test run)
        if name != "read_file" and intact(prev.message, prev.output):
            self._count_repeat(name, args)
            return ToolResult(
                True,
                f"{REPEAT_PREFIX} You made this exact lookup {ago} call(s) ago and nothing changed "
                "since: the full result is still above in your history. Use it.",
            )
        # The earlier result was pruned from the history: reading again is fair, once or twice.
        # Past that it is the loop of contas Sprint 2 (S-045 T3: 40 rounds, no write, the same
        # 200-line blocks read 5-6 times each because they never fit the pruning budget): it
        # counts as a repeat, and `after` tells the model to write.
        key = call_key(name, args)
        self._rereads[key] += 1
        if self._rereads[key] >= REREAD_LIMIT:
            self._count_repeat(name, args)
        return None

    def _lost_read(self, args: dict[str, Any]) -> bool:
        """A read of a file read before, unchanged since, whose result the compaction pruned from
        the history (it is no longer whole there): granted once per file content, so reading the
        same pruned text again and again is still the loop of contas S-045."""
        if self.aci is None:
            return False
        fp = self.aci.fingerprint(str(args.get("path") or ""))
        if fp is None:
            return False
        rel, sha = fp
        if (rel, sha) in self._regranted:
            return False
        reads = [r for r in self._reads.get(rel, []) if r.sha == sha]
        if reads and not any(intact(r.message, r.output) for r in reads):
            self._regranted.add((rel, sha))
            return True
        return False

    def _count_repeat(self, name: str, args: dict[str, Any]) -> None:
        self.repeats += 1
        self.streak += 1
        self.repeated[short_call(name, args)] += 1

    @property
    def stuck(self) -> bool:
        """The task should stop: `repeat_limit` lookups answered from memory with no change, or
        three explore nudges ignored in a row (contas Sprint 2, S-047 T3: 52 reads, 4 nudges and
        no write in 40 rounds; the nudges had no consequence and the round limit ended it 12
        minutes later)."""
        repeated = bool(self.repeat_limit) and self.streak >= self.repeat_limit
        return repeated or self.exploring or self.stalled

    @property
    def stalled(self) -> bool:
        return self.unchanged >= STALL_STOP_AT or (self.green and self.unchanged >= GREEN_STOP_AT)

    @property
    def exploring(self) -> bool:
        return bool(self.explore_nudge) and self.reads_in_a_row >= EXPLORE_NUDGES_TO_STOP * (
            self.explore_nudge
        )

    def stop_reason(self) -> str:
        """Why `stuck` stopped the task, in English for the next attempt and the Architect. It
        always said "it repeated lookups N times", with N = 0 when exploring or a stall stopped it
        (tamagotchi SF-060B's T8 and T9, 08/11): the next try and the diagnosis read a cause that
        was not the one."""
        if self.repeat_limit and self.streak >= self.repeat_limit:
            return f"it repeated lookups {self.streak} times with nothing changed in between"
        if self.exploring:
            return (
                f"it made {self.reads_in_a_row} lookups in a row without writing anything, "
                "past the nudges to write"
            )
        if self.stalled and self.green:
            return f"its tests were green and it made {self.unchanged} more calls without changing a file"
        if self.stalled:
            return f"it made {self.unchanged} calls in a row without changing a file"
        return "it went in circles"

    def summary(self, limit: int = 4) -> str:
        """The calls repeated most, for the diagnosis the next attempt reads."""
        # a call made once is not a repetition (SP-025, finding 87: "read_file … (x1)")
        repeated = ", ".join(
            f"{call} (x{n})" for call, n in self.repeated.most_common(limit) if n > 1
        )
        if self.exploring:
            lead = f"{self.reads_in_a_row} lookups in a row without writing anything"
            return f"{lead}; {repeated}" if repeated else lead
        return repeated

    def after(
        self, name: str, args: dict[str, Any], result: ToolResult, message: Message | None
    ) -> str:
        """Record a call that ran (or was answered by `before`). Returns guidance to append to
        its result, or ""."""
        self.calls += 1
        if self._version != self._version_seen:  # the call changed the tree: a fresh start
            self._version_seen = self._version
            self.streak = 0
            self._rereads.clear()  # the code changed: reading it again is new information
        repeated = result.output.startswith(REPEAT_PREFIX)
        if (name in LOOKUP_TOOLS or name in RUN_TOOLS) and not repeated and result.ok:
            self._seen[call_key(name, args)] = _Seen(
                self._version, result.output, message, self.calls
            )
            if name == "read_file":
                self._record_read(args, result.output, message)
        notes: list[str] = []
        free, self._free = self._free, False  # a read the compaction made necessary
        if name in LOOKUP_TOOLS and self._rereads.get(call_key(name, args), 0) >= REREAD_LIMIT:
            notes.append(REREAD_NOTE.format(n=self._rereads[call_key(name, args)] + 1))
        if name in LOOKUP_TOOLS and free:
            pass  # not a lookup of the budget: the factory took the text away
        elif name in LOOKUP_TOOLS:
            path = str(args.get("path") or "")
            if path and path not in self.read_paths:
                self.read_paths.append(path)
            self.since_write += 1
            if self.write_budget and self.since_write % self.write_budget == 0:
                self.nudges += 1
                notes.append(WRITE_NOW.format(n=self.since_write))
            self.reads_in_a_row += 1
            if self.explore_nudge and self.reads_in_a_row % self.explore_nudge == 0:
                self.nudges += 1
                notes.append(EXPLORE_NUDGE.format(n=self.reads_in_a_row))
        elif name in WRITE_TOOLS or name in RUN_TOOLS:
            self.reads_in_a_row = 0
        if name in RUN_TOOLS:
            self.checked = True
        if name == "run_tests":
            text = result.output or ""
            self.green = bool(result.ok and _GREEN.search(text) and not _RED.search(text))
            if self.green:
                self.unchanged = 0  # counted from the green run
        if name in WRITE_TOOLS and result.ok:
            self.green = False
            self.unchanged = 0
        elif self.checked and not free:
            self.unchanged += 1
            if self.unchanged == STALL_NOTE_AT:
                self.nudges += 1
                notes.append(STALL_NOTE.format(n=self.unchanged))
        if name in WRITE_TOOLS:
            if result.ok:
                self.writes += 1
                self.since_write = 0
            streak = 0 if result.ok else self._fails.get(name, 0) + 1
            self._fails[name] = streak
            if streak and streak % 3 == 0:
                hint = WRITE_FAIL_HINT.get(name, GENERIC_FAIL_HINT)
                notes.append(hint.format(n=streak, tool=name))
        return "\n\n".join(notes)
