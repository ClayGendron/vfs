"""Grep over the gram index: refusal gate, posting ladder, overlay scan.

The read side of content search, one coherent epoch per call: compile
the caller's pattern (outside the grep pattern language classifies
invalid), read the folded gram plan off the parse the compiled matcher
keeps, so the index is asked for what the matcher requires and no more,
refuse a pattern with no gram predicate unless ``allow_scan=True`` opts
into the scan tier, intersect the rarest posting lists into candidate
entries — one call into the engine's candidate kernel, which decodes,
intersects, unions, meets the segment-bounded glob scope's allow-list
*before* the candidate budget (so the budget counts scoped candidates and
truncation can never drop in-scope rows), and caps, so doc ids never
materialize here until capped — apply the structural gates off the
rows' own stored facts (no per-candidate ``Path``; each tier's rows
judged in one hop on the offload pool, under the call's wall) before
any content fetch, verify every candidate through the shared matcher (batched per
content batch on the process's offload pool, the absolute wall
deadline crossing the hop), and union the flag-partitioned scan side
(``NOT encoded``) so index staleness can never lose a match.
The scan side reads the body of a file awaiting the index only when the
file's signature admits the pattern: a write leaves that small filter over
the text's trigrams beside the text, and the statement that nominates the
files tests it, so the candidate budget counts bodies to read and not files
awaiting the index. A file with no valid signature is read as before. A body
altered in the table without the store's knowledge is judged by the
signature of the text its entry names, as an indexed body is judged by its
postings, so text only the altered body holds is not found while the file
awaits the index.
``invert_match`` is scan-shaped by construction — no occurrence index
narrows non-matches, and no signature does — and runs the scan tier
without ``allow_scan``; the refusal gate is pattern-shaped.

Epoch coherence is detected, never assumed: engines without a
repeatable-read pin read each statement at its own snapshot, so after
the last epoch-dependent read the generation is re-read — movement means
a rival publish, full or delta, landed mid-call and the whole call redrives via
:class:`StaleSnapshot` (reclaim commits strictly after the publish
CAS, so every observable mix moves the generation first). On pinned
engines the re-read is a same-snapshot no-op. The overlay-emptiness
verdict follows the same discipline: the preamble's combined
pointer+EXISTS read is advisory — a non-empty verdict settles the
decision (the scan tier will run after the index tier, and no second
combined read is issued) — while skipping the scan is authorized only
by re-issuing the combined read *after* the candidate fetch it
vouches for. A rival
demotion committed before the fetch is committed before that read, so
the verdict sees it and the scan runs; a demotion committed after the
fetch means the fetch served the still-encoded row. Either way the
row is served with no isolation assumption, and the late read doubles
as the epoch recheck, so the skip path's statement count is unchanged.

An index built under other gram options is never read: its fold may
keep apart letters the matcher equates. The generations read carries a
flag a row, and a live generation whose format version or gram half is
not the running code's refuses the index-side call ``unavailable``,
naming ``rebuild``. The search half is not read, so a change to search's
options alone leaves grep answering from its index.

Runtime budgets bound work, never correctness silently: a capped call
carries a warning-severity truncation record naming the refine moves.
One declared exemption: the rarest gram of each AND-group is fetched
even when it alone exceeds ``POSTING_BYTE_BUDGET`` — strict
enforcement would silently lose index-side matches. The exemption is
per OR branch, so a wide-alternation union's fetch cost grows with
its branch count; that width is deliberately uncapped (bulk unions —
IOC lists, symbol sweeps — are a supported shape) and is bounded by
the wall-clock deadline instead, consulted between branches. The scan
tier's count, byte and metering laws are the ones search's overlay reads
(``SCAN_TIER_BUDGET`` and ``stored_size`` in ``scope.py``,
``CONTENT_BYTE_BUDGET`` in ``vfs.offload``); grep spends the count as one pool its index side draws
from first. When the index side alone saturates it the scan overlay is
never consulted, and the truncation record says so by name and carries
what each tier took against the budget.

Every function takes the op's live session and only executes SELECTs;
none begins or commits — ``backend.py`` owns the transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any, Final, NamedTuple

from pydantic_core import PydanticUndefined
from sqlalchemy import and_, case, func, select

from vfs.batching import byte_chunked
from vfs.deadline import (
    WALL_TIME_BUDGET,
    WALL_TIME_CAUSE,
    Deadline,
    ReadBudget,
    current_read_budget,
    current_verb_ceilings,
)
from vfs.models import GrepHit, GrepLine
from vfs.models.code_grams import GramOr, gram_query
from vfs.models.postings import PostingCorruptionError
from vfs.native import extension
from vfs.offload import CONTENT_BYTE_BUDGET, VerifyOffload, judge_rows, wall_truncation
from vfs.paths import Path
from vfs.pattern_matching import (
    Body,
    PatternError,
    compile_gates,
    compile_verifier,
)
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused
from vfs.storage.backends.database.descent import reported_rows
from vfs.storage.backends.database.dialects import StaleSnapshot, arm_budget, chunked
from vfs.storage.backends.database.fresh import signed_scan
from vfs.storage.backends.database.indexing import (
    GRAM_DRIFT,
    INDEX_FORMAT_VERSION,
    OPTIONS_HALF,
    Epoch,
    current_generation,
    gram_options_digest,
    index_options_refusal,
    is_live,
    pointer_with_overlay,
)
from vfs.storage.backends.database.membership import live_chunks, membership
from vfs.storage.backends.database.pathterms import allow_list_ids
from vfs.storage.backends.database.reads import (
    CHANNEL_ARM_BINDS,
    DERIVED_FIELDS,
    content_for_entries,
    effective_columns,
    kind_membership,
    meta_scoped,
    scope_facts,
    side_scope,
    vid_of,
)
from vfs.storage.backends.database.scope import (
    FETCH_RIDE,
    SCAN_TIER_BUDGET,
    Pushdown,
    entries_for_scan,
    passes_gates,
    pushdown_terms,
    scope_channels,
    scope_exclusions,
    stored_size,
    trash_scope,
)
from vfs.storage.backends.database.seams import seam

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.code_grams import GramKey, GramQuery
    from vfs.models.rows import VFSTables
    from vfs.ops import CaseMode, GrepOutputMode
    from vfs.pattern_matching import GlobGates
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.reads import AdmittedScope
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

# Posting bytes decoded per call. The candidate count, the body bytes and the
# wall are shared laws with homes of their own. A tripped budget truncates with a warning.
POSTING_BYTE_BUDGET: Final = 4 * 1024 * 1024

# Rarest-first intersection width — selectivity saturates by four grams.
_INTERSECT_GRAMS: Final = 4

# Scoped-defer pricing, measured on the linux-scale store: ~75 µs to fetch
# and verify one candidate, ~0.055 µs per posting byte fetched+decoded+
# intersected, ~500 µs of statement setup per AND-group.
_CANDIDATE_COST_US: Final = 75.0
_POSTING_COST_US_PER_BYTE: Final = 0.055
_GROUP_SETUP_US: Final = 500.0

_REFINE_GUIDANCE: Final = "narrow the pattern, add globs or ext filters, or scope with paths"

_GREP_HIT_DEFAULTS: Final[dict[str, Any]] = {
    name: field.default for name, field in GrepHit.model_fields.items() if field.default is not PydanticUndefined
}
_GREP_LINE_FIELDS: Final[frozenset[str]] = frozenset({"number", "start", "end", "content"})


DocIds = Annotated[list[int], "sorted entries-table surrogate ids - the posting doc ids"]


class PostingMeta(NamedTuple):
    """One posting row's price-list facts: priced before any blob is fetched."""

    doc_count: int
    byte_size: int


class LiveGenerations(NamedTuple):
    """The live set, and whether every generation in it, the pointer's own among them, has the running gram half."""

    epochs: tuple[Epoch, ...]
    current: bool


async def live_generations(session: AsyncSession, tables: VFSTables, pointer: Epoch | None) -> LiveGenerations:
    """The live set's one statement, with a flag a row: its format version and gram half are the running code's.

    The statement is :func:`~vfs.storage.backends.database.indexing.live_set`'s with one more item. The flag is
    computed in the statement, so no hash crosses the wire; the ``CASE`` carries it on an engine with no boolean
    in a select list. A pointer whose row is absent is not current: its index cannot be checked.
    """
    if pointer is None:
        return LiveGenerations((), True)
    epochs = tables.gram_epochs
    gram_half = func.substr(epochs.c.options_hash, 1, OPTIONS_HALF)
    fresh = and_(epochs.c.format_version == INDEX_FORMAT_VERSION, gram_half == gram_options_digest())
    stmt = select(epochs.c.epoch, case((fresh, 1), else_=0)).where(is_live(tables, pointer))
    rows = (await session.execute(stmt.order_by(epochs.c.epoch))).all()
    live = tuple(epoch for epoch, _flag in rows)
    return LiveGenerations(live, pointer in live and all(flag == 1 for _epoch, flag in rows))


async def grep_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    executor: Executor,
    *,
    pattern: str,
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    globs: tuple[str, ...],
    globs_not: tuple[str, ...],
    case_mode: CaseMode,
    fixed_strings: bool,
    word_regexp: bool,
    invert_match: bool,
    before_context: int,
    after_context: int,
    output_mode: GrepOutputMode,
    max_count: int | None,
    allow_scan: bool,
    columns: frozenset[str] | None,
    mint: VidMint,
    wall_seconds: float = WALL_TIME_BUDGET,
    view: Visibility | None = None,
    kept_out: Sequence[str] = (),
    scope: AdmittedScope | None = None,
) -> Rows[GrepHit]:
    """One row per matching entry, index side unioned with the scan side.

    Scoping arrives in one shape: the ``globs`` channels are entry-wide,
    and every root strictly beneath the entry rides beside the arms as
    *scope*, admitted at the seam, in the same one call and snapshot.
    Every tier reads the scope under the prefilter its side chose (see
    ``AdmittedScope.composed``): the roots composed with the arms join
    the allow-list, the pushdown and the scan side's pattern fan, or
    past the composed prefilter's limit the allow-list gains one
    ``root/**`` arm per root, the pushdown the arms' facts, the scan side
    glob's root fan. Under either, the arms are judged once against each
    row's remainder under every covering root. Root assertions stay the
    router's. *wall_seconds* is the caller-configured wall-clock
    budget; the declared default keeps direct callers honest. Under a
    partial *view* every candidate passes the view beside the structural
    gates, before any body is fetched, so the matcher never reads a row
    the caller cannot see. The scan tier's cut counts only rows the caller may read; the index side's cuts,
    over surrogate ids, still count hidden ones, files awaiting the index among them. *kept_out* names the
    directories whose bodies no index takes and the caller reaches: their files that await nothing are read
    by one more fetch of the scan tier, bounded to those directories, so no other caller's grep visits them.
    """
    try:
        admissions, trashed = trash_scope(globs, scope)
        exclusions = scope_exclusions(globs_not, trashed=trashed)
    except PatternError as exc:
        return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))
    side = side_scope(scope, trashed=trashed)
    try:
        verifier = compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=word_regexp, case_mode=case_mode)
    except PatternError as exc:
        error = classified(ErrorKind.invalid, detail=f"grep pattern {pattern!r}: {exc}")
        return refused("grep", error)
    plan = gram_query(verifier.gram_plan())
    if plan.is_any() and not invert_match and not allow_scan:
        detail = (
            f"grep pattern {pattern!r} yields no indexable literal; "
            f"request the scan tier (allow_scan), or {_REFINE_GUIDANCE}"
        )
        return refused("grep", classified(ErrorKind.unindexable_pattern, detail=detail))
    scan_all = invert_match or plan.is_any()

    errors: list[ResultError] = []
    gates = compile_gates(admissions, exclusions, ext=ext, ext_not=ext_not, marked=meta_scoped, scope=side)
    wanted = gates.wanted
    channels = scope_channels(admissions, side, None if scope is None else scope.composed(trashed=trashed))
    channel = channels.allowed
    gated = bool(gates.has_patterns or gates.scoped or gates.wanted or gates.unwanted)
    fetched = effective_columns(columns, content=columns is not None)
    deadline = Deadline.after(wall_seconds)
    # Channel fan in arms: the pruning loop spends one statement per arm
    # and the fetch one OR branch per arm, so both consumers share it.
    fan_arms = arm_budget(profile, parameter_budget, CHANNEL_ARM_BINDS)

    candidates: dict[str, RowMapping] = {}
    truncations: list[str] = []
    generation, live, overlay_empty = 0, (), False
    scanned = 0
    if not scan_all:
        snapshot = await pointer_with_overlay(session, tables)
        generation, overlay_empty = snapshot.generation, snapshot.overlay_empty
        generations = await live_generations(session, tables, snapshot.pointer)
        if not generations.current:
            # Refused only on the snapshot the pointer was read on: a rebuild published since is a redrive.
            if await current_generation(session, tables) != generation:
                raise StaleSnapshot("the index generation moved mid-grep")
            return refused("grep", index_options_refusal(GRAM_DRIFT))
        live = generations.epochs
        await seam("grep:after-pointer-read")
        # The allow-list joins nomination before the budget: the budget
        # counts scoped candidates, so truncation cannot drop in-scope rows.
        allow = await allow_list_ids(
            session,
            tables,
            profile,
            membership_budget,
            channel,
            fan_arms=fan_arms,
            deadline=deadline,
        )
        if allow is not None and not allow:
            doc_ids: DocIds = []
            nominated_count = 0
        else:
            try:
                laddered = await _index_doc_ids(session, tables, profile, membership_budget, live, plan, allow)
            except PostingCorruptionError as exc:
                error = classified(ErrorKind.internal, detail=f"grep posting blob is corrupt: {exc}")
                return refused("grep", error)
            if laddered is None:
                # The ladder priced above verifying the whole scope: the
                # allow-list itself is the candidate set, a lawful superset.
                assert allow is not None
                doc_ids, nominated_count = allow[:SCAN_TIER_BUDGET], len(allow)
            else:
                doc_ids, nominated_count = laddered
        if nominated_count > SCAN_TIER_BUDGET and "candidate budget" not in truncations:
            truncations.append("candidate budget")
        pushdown = pushdown_terms(
            tables.entry,
            profile,
            fan_arms,
            membership_budget,
            channels.facts,
            wanted,
            hide_meta=not (gates.admissions or gates.scoped),
            trashed=trashed,
        )
        indexed = await _entries_for_docs(
            session, tables, profile, membership_budget, doc_ids, fetched, pushdown, view=view
        )
        admitted, completed = await _gated(executor, gates, indexed, gated=gated, trashed=trashed, deadline=deadline)
        if not completed and WALL_TIME_CAUSE not in truncations:
            truncations.append(WALL_TIME_CAUSE)
        for mapping in admitted:
            if view is None or view.holds(mapping, view.need):
                candidates[mapping["path"]] = mapping
    if deadline.expired() and WALL_TIME_CAUSE not in truncations:
        truncations.append(WALL_TIME_CAUSE)
    index_admitted = len(candidates)

    skip_verified = False
    if not truncations or truncations == ["candidate budget"]:
        remaining = SCAN_TIER_BUDGET - index_admitted
        if remaining <= 0:
            # The overlay was never consulted: freshly-written scan-side
            # entries are absent, and the record must say so by name.
            if "candidate budget" in truncations:
                truncations.remove("candidate budget")
            truncations.append("candidate budget, with the unindexed overlay not consulted")
        else:
            if not scan_all and overlay_empty:
                # The preamble verdict was advisory: the verdict that skips
                # the scan is read after the statements it vouches for.
                again = await pointer_with_overlay(session, tables)
                if again.generation != generation:
                    raise StaleSnapshot("the index generation moved mid-grep")
                skip_verified = overlay_empty = again.overlay_empty
            if not overlay_empty:
                nominated, overflow = await entries_for_scan(
                    session,
                    tables,
                    profile,
                    parameter_budget,
                    membership_budget,
                    (*gates.admissions, *channels.prefilter),
                    wanted,
                    everything=scan_all,
                    fetched=fetched,
                    limit=remaining,
                    deadline=deadline,
                    trashed=trashed,
                    scope_roots=channels.roots,
                    scope_facts=scope_facts(tables.entry, profile, parameter_budget, membership_budget, channels.arms),
                    view=view,
                    signed=None if scan_all else signed_scan(tables, profile, verifier.gram_plan()),
                )
                scanned = len(nominated)
                if overflow and "candidate budget" not in truncations:
                    truncations.append("candidate budget")
                admitted, completed = await _gated(
                    executor, gates, nominated, gated=gated, trashed=trashed, deadline=deadline
                )
                if not completed and WALL_TIME_CAUSE not in truncations:
                    truncations.append(WALL_TIME_CAUSE)
                for mapping in admitted:
                    candidates.setdefault(mapping["path"], mapping)
            room = remaining - scanned
            if kept_out and not scan_all and room > 0:
                # Bodies no index takes await nothing: they are read by the range of their directory.
                nominated, overflow = await entries_for_scan(
                    session,
                    tables,
                    profile,
                    parameter_budget,
                    membership_budget,
                    (*gates.admissions, *channels.prefilter),
                    wanted,
                    everything=False,
                    fetched=fetched,
                    limit=room,
                    deadline=deadline,
                    trashed=trashed,
                    scope_roots=channels.roots,
                    scope_facts=scope_facts(tables.entry, profile, parameter_budget, membership_budget, channels.arms),
                    view=view,
                    kept_out=kept_out,
                )
                scanned += len(nominated)
                if overflow and "candidate budget" not in truncations:
                    truncations.append("candidate budget")
                admitted, completed = await _gated(
                    executor, gates, nominated, gated=gated, trashed=trashed, deadline=deadline
                )
                if not completed and WALL_TIME_CAUSE not in truncations:
                    truncations.append(WALL_TIME_CAUSE)
                for mapping in admitted:
                    candidates.setdefault(mapping["path"], mapping)
    if deadline.expired() and WALL_TIME_CAUSE not in truncations:
        truncations.append(WALL_TIME_CAUSE)
    if not scan_all and not skip_verified and await current_generation(session, tables) != generation:
        # A rival publish landed mid-call: the tiers this call read are
        # a mix of index states. Redrive whole from a fresh session.
        raise StaleSnapshot("the index generation moved mid-grep")

    ordered = [candidates[path] for path in sorted(candidates)]
    rows: list[GrepHit] = []
    # The projection and populated mask are call-invariant: hoist them
    # out of the per-row assembly path.
    projected = tuple(fetched - {"content"} - DERIVED_FIELDS)
    carry_content = "content" in fetched and output_mode == "lines"
    budget: ReadBudget | None = None
    if carry_content:
        budget = current_read_budget()
        if budget is None and (byte_cap := current_verb_ceilings().read_bytes) is not None:
            budget = ReadBudget(limit=byte_cap)
    row_mask = fetched if carry_content else fetched - {"content"}
    if output_mode == "lines":
        row_mask = row_mask | {"lines"}
    elif output_mode == "count":
        row_mask = row_mask | {"count"}
    mask = frozenset(row_mask)
    # Verify leaves the loop: each batch call runs on the executor, the absolute
    # deadline crossing the hop. Batches stay sequential by law.
    verify = VerifyOffload(verifier, executor)
    content_capped = False
    for batch in byte_chunked(ordered, stored_size, CONTENT_BYTE_BUDGET):
        if deadline.expired():
            if WALL_TIME_CAUSE not in truncations:
                truncations.append(WALL_TIME_CAUSE)
            break
        ids = [m["entry_id"] for m in batch]
        contents = await content_for_entries(session, tables, profile, membership_budget, ids)
        paired = [(m, text) for m in batch if (text := contents.get(m["entry_id"])) is not None]
        if not paired:
            continue
        texts = [text for _, text in paired]
        if output_mode in ("files", "count"):
            cap = 1 if output_mode == "files" else max_count
            counts, completed = await verify.count_lines(texts, cap=cap, invert=invert_match, deadline=deadline)
            for (mapping, text), count in zip(paired, counts, strict=True):
                if count:
                    counted = count if output_mode == "count" else None
                    rows.append(
                        _observe_hit(
                            mapping, projected, mask, text, None, counted, carry_content=carry_content, mint=mint
                        )
                    )
        else:
            spans, completed = await verify.hit_lines(
                texts,
                before=before_context,
                after=after_context,
                cap=max_count,
                invert=invert_match,
                deadline=deadline,
            )
            for (mapping, text), row in zip(paired, spans, strict=True):
                if row:
                    if budget is not None:
                        body_size = len(text) if isinstance(text, bytes) else len(text.encode("utf-8"))
                        if not budget.charge(body_size):
                            truncations.append(f"{budget.limit}-byte wire ceiling")
                            content_capped = True
                            break
                    lines = tuple(
                        GrepLine.model_construct(
                            _fields_set=set(_GREP_LINE_FIELDS), number=m, start=s, end=e, content=c
                        )
                        for s, e, m, c in row
                    )
                    hit = _observe_hit(
                        mapping, projected, mask, text, lines, None, carry_content=carry_content, mint=mint
                    )
                    rows.append(hit)
        if content_capped:
            break
        if not completed:
            # The matcher hit the wall mid-batch: bodies it never reached
            # are unverified, so the record must say so loudly.
            if WALL_TIME_CAUSE not in truncations:
                truncations.append(WALL_TIME_CAUSE)
            break
    # The count record says what each tier took of the pool; the wall's carries nothing.
    took = {"scanned": scanned, "index": index_admitted, "budget": SCAN_TIER_BUDGET}
    for reason in truncations:
        if reason == WALL_TIME_CAUSE:
            errors.append(wall_truncation(_REFINE_GUIDANCE))
        else:
            detail = f"at the {reason}; {_REFINE_GUIDANCE}"
            errors.append(classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data=took))
    return Rows[GrepHit](ops=("grep",), rows=reported_rows(rows, trashed=trashed), errors=errors)


# ---------------------------------------------------------------------------
# The ladder — posting metadata, rarest-first intersection, doc→entry
# ---------------------------------------------------------------------------


async def _index_doc_ids(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    plan: GramQuery,
    allow: DocIds | None,
) -> tuple[DocIds, int] | None:
    """At most ``SCAN_TIER_BUDGET`` sorted candidate doc ids for *plan*
    over the caller-read *live* set, plus the uncapped count.

    An empty live set means no content row is encoded: the index side
    is empty and the scan side owns everything. The caller owns the
    generation read — its post-ladder re-read detects a mid-call publish.
    Each AND-group goes to the kernel once per segment holding all its
    chosen grams: an entry's postings for one version live whole in one
    segment, so the groups union across segments and admit no phantom.
    The posting-byte budget is enforced before any blob fetch via the
    stored ``byte_size``.

    The ladder is priced before any blob is fetched: one metadata read
    covers every AND-group, the rarest-first choice fixes the byte bill,
    and when *allow* (the scoped allow-list) is cheaper to verify
    outright than that bill, the return is ``None`` — the caller takes
    the allow-list itself as the candidate set, a lawful superset. The
    chosen blobs then go to the engine's candidate kernel in one call:
    AND within each group rarest-first, OR across groups, the allow-list
    met, the cap applied — sub-millisecond even on the widest ladders,
    so the wall deadline is the fetches' concern, consulted by the
    caller after the ladder. A malformed blob raises
    :class:`PostingCorruptionError` with the codec's refusal.
    """
    if not live:
        return [], 0
    groups = _plan_groups(plan)
    grams = sorted({gram for group in groups for gram in group})
    meta = await _posting_meta(session, tables, profile, membership_budget, live, grams)
    chosen = _choose_grams(groups, meta)
    if allow is not None and _ladder_defers(chosen, meta, len(allow)):
        return None
    wanted = sorted({gram for group_chosen in chosen if group_chosen for gram in group_chosen})
    blobs = await _posting_blobs(session, tables, profile, membership_budget, live, wanted)
    # None: a required gram indexes nothing, the group is empty. []: a
    # gramless group — it nominates nothing either way. Both drop here.
    fed = [
        [blobs[(epoch, gram)] for gram in group_chosen]
        for group_chosen in chosen
        if group_chosen
        for epoch in live
        if all((epoch, gram) in blobs for gram in group_chosen)
    ]
    try:
        return extension().candidate_ids(fed, allow, SCAN_TIER_BUDGET)
    except ValueError as exc:
        raise PostingCorruptionError(str(exc)) from exc


def _plan_groups(plan: GramQuery) -> list[tuple[GramKey, ...]]:
    """The plan's AND-groups in union order, each as its required grams."""
    if isinstance(plan, GramOr):
        groups: list[tuple[GramKey, ...]] = []
        for branch in plan.branches:
            groups.extend(_plan_groups(branch))
        return groups
    return [tuple(sorted(plan.required_grams()))]


def _choose_grams(
    groups: Sequence[tuple[GramKey, ...]], meta: dict[GramKey, PostingMeta]
) -> list[list[GramKey] | None]:
    """Each group's fetch list, rarest-first under the shared byte budget.

    ``None`` marks a group with a gram that indexes nothing — no entry
    can match it. The rarest gram of each group is budget-exempt, so a
    wide union's byte bill grows with its group count by design.
    """
    budget = POSTING_BYTE_BUDGET
    out: list[list[GramKey] | None] = []
    for group in groups:
        if any(gram not in meta for gram in group):
            out.append(None)
            continue
        chosen: list[GramKey] = []
        for gram in sorted(group, key=lambda key: meta[key].doc_count):
            size = meta[gram].byte_size
            if chosen and (len(chosen) >= _INTERSECT_GRAMS or size > budget):
                break
            chosen.append(gram)
            budget -= size
        out.append(chosen)
    return out


def _ladder_defers(chosen: Sequence[list[GramKey] | None], meta: dict[GramKey, PostingMeta], allow_size: int) -> bool:
    """Whether verifying the whole scope outright beats fetching the blobs.

    Both sides priced from measurement: the ladder at a per-group setup
    charge plus a per-byte fetch+decode+intersect rate over the chosen
    blobs, the scope at the per-candidate fetch+verify cost. Deferring
    only ever trades index work for verify work — recall is untouched.
    """
    posting_us = sum(
        _GROUP_SETUP_US + sum(meta[gram].byte_size for gram in group) * _POSTING_COST_US_PER_BYTE
        for group in chosen
        if group
    )
    return posting_us > allow_size * _CANDIDATE_COST_US


async def _posting_meta(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    grams: Sequence[GramKey],
) -> dict[GramKey, PostingMeta]:
    """``gram → PostingMeta`` for the grams present in any segment of *live*, summed across the set."""
    posting = tables.posting_list
    meta: dict[GramKey, PostingMeta] = {}
    for epochs, chunk in live_chunks(live, list(grams), membership_budget):
        stmt = select(posting.c.gram_key, posting.c.doc_count, posting.c.byte_size).where(
            membership(posting.c.epoch, epochs, profile), membership(posting.c.gram_key, chunk, profile)
        )
        for row in await session.execute(stmt):
            seen = meta.get(row.gram_key, PostingMeta(0, 0))
            meta[row.gram_key] = PostingMeta(seen.doc_count + row.doc_count, seen.byte_size + row.byte_size)
    return meta


async def _posting_blobs(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    grams: Sequence[GramKey],
) -> dict[tuple[int, GramKey], bytes]:
    """``(epoch, gram) → encoded posting blob`` — fetched only for the chosen grams, in every live segment."""
    posting = tables.posting_list
    blobs: dict[tuple[int, GramKey], bytes] = {}
    for epochs, chunk in live_chunks(live, list(grams), membership_budget):
        stmt = select(posting.c.epoch, posting.c.gram_key, posting.c.postings).where(
            membership(posting.c.epoch, epochs, profile), membership(posting.c.gram_key, chunk, profile)
        )
        for row in await session.execute(stmt):
            blobs[(row.epoch, row.gram_key)] = row.postings
    return blobs


async def _entries_for_docs(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    doc_ids: DocIds,
    fetched: frozenset[str],
    pushdown: Pushdown,
    *,
    view: Visibility | None = None,
) -> list[RowMapping]:
    """Candidate doc ids resolved to their live, encoded entry rows.

    The id-first shape: entry rows come back without content — the
    structural gates run before any content is fetched. ``size_bytes``
    always rides along (it prices the content batches), and ``ext`` and
    ``name`` ride for the string gate. *pushdown* carries its true bind
    spend, which shrinks the id chunk beside the statement's own base
    facts so the executed parameter count stays inside the budgets.
    Under a partial *view* with a range source, the view's single-statement
    row predicate rides beside the id chunk so hidden candidates never
    cross the wire.
    """
    entry = tables.entry
    columns = [entry.c.entry_id, *(entry.c[field] for field in sorted((fetched | FETCH_RIDE) - {"content", "vid"}))]
    # The kind membership charges its element width; the encoded flag
    # renders as an inline literal on every dialect and binds nothing.
    kinds = kind_membership(entry)
    available = membership_budget - pushdown.binds - kinds.binds
    vis_filter = None if view is None else view.row_predicate(include_directories=False)
    if vis_filter is not None and vis_filter[1] > (available - 1) // 2:
        vis_filter = None
    vis_terms = (vis_filter[0],) if vis_filter is not None else ()
    vis_binds = vis_filter[1] if vis_filter is not None else 0
    per_chunk = max(1, available - vis_binds)
    rows: list[RowMapping] = []
    for chunk in chunked(doc_ids, per_chunk):
        stmt = select(*columns).where(
            membership(entry.c.id, chunk, profile), entry.c.encoded, kinds.predicate, *pushdown.terms, *vis_terms
        )
        rows.extend((await session.execute(stmt)).mappings())
    return rows


# ---------------------------------------------------------------------------
# The scan side — structural prefilter, bounded fetch, permanent overlay
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _gated(
    executor: Executor,
    gates: GlobGates,
    rows: Sequence[RowMapping],
    *,
    gated: bool,
    trashed: bool,
    deadline: Deadline,
) -> tuple[list[RowMapping], bool]:
    """The rows that pass the structural gates, judged in one hop, and whether every row was judged.

    An ungated call passes every row as fetched: the pushdown already
    carries the tombstone side and the meta exclusion.
    """
    if not gated:
        return list(rows), True
    verdicts, completed = await judge_rows(
        executor, gates, [(mapping["path"], mapping["name"]) for mapping in rows], deadline=deadline
    )
    admitted = [
        mapping
        for mapping, verdict in zip(rows, verdicts, strict=True)
        if passes_gates(mapping, gates, verdict, trashed=trashed)
    ]
    return admitted, completed


def _observe_hit(
    mapping: RowMapping,
    projected: tuple[str, ...],
    mask: frozenset[str],
    text: Body,
    lines: tuple[GrepLine, ...] | None,
    count: int | None,
    *,
    carry_content: bool,
    mint: VidMint,
) -> GrepHit:
    """One result row; only ``lines`` mode may carry the body.

    ``files`` and ``count`` verdicts retain no content — the body was
    needed to verify, never to report. Only hit rows reach here, so a
    bytes-fetched body decodes exactly once per hit. *projected* (the
    non-content fetched fields) and *mask* (the populated set) are
    call-invariant, hoisted by the caller off the per-row path.
    """
    values: dict[str, Any] = {field: mapping[field] for field in projected}
    # Stored paths passed the gate at write time; re-brand without re-gating.
    values["path"] = Path._brand(mapping["path"])
    if carry_content:
        values["content"] = text if isinstance(text, str) else text.decode("utf-8", "surrogatepass")
    if lines is not None:
        values["lines"] = lines
    if count is not None:
        values["count"] = count
    if "vid" in mask:
        values["vid"] = vid_of(mint, mapping)
    values["populated"] = mask
    return GrepHit.model_construct(_fields_set=set(values), **{**_GREP_HIT_DEFAULTS, **values})
