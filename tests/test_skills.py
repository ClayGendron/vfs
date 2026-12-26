"""Tests for vfs.skills — the Skill value object and its entry projection."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from vfs import AsyncVirtualFileSystem, Authority
from vfs import skills as skills_module
from vfs.paths import Path, RelativePath
from vfs.results import ErrorKind
from vfs.skills import (
    SKILL_FRONTMATTER_BYTES,
    ManifestHead,
    Skill,
    SkillResource,
    frontmatter_unclosed,
    manifest_faults,
    manifest_head,
)


def _frontmatter(manifest: str | None) -> dict:
    """Parse the YAML frontmatter block out of a rendered SKILL.md."""
    assert manifest is not None and manifest.startswith("---\n")
    return yaml.safe_load(manifest.split("---\n")[1])


# ---------------------------------------------------------------------------
# Construction validation
# ---------------------------------------------------------------------------


class TestSkillValidation:
    def test_minimal_skill_constructs(self) -> None:
        skill = Skill(name="pdf-processing", description="Handle PDFs. Use for PDF work.")
        assert skill.name == "pdf-processing"
        assert skill.instructions == ""

    @pytest.mark.parametrize(
        "bad_name",
        ["PDF", "-pdf", "pdf-", "pdf--processing", "pdf_processing", "pdf/processing", "", "a" * 65],
    )
    def test_invalid_names_rejected(self, bad_name: str) -> None:
        with pytest.raises(ValidationError, match="name"):
            Skill(name=bad_name, description="ok")

    def test_empty_description_rejected(self) -> None:
        with pytest.raises(ValidationError, match="description"):
            Skill(name="x", description="")

    def test_overlong_description_rejected(self) -> None:
        with pytest.raises(ValidationError, match="description"):
            Skill(name="x", description="a" * 1025)

    def test_overlong_compatibility_rejected(self) -> None:
        with pytest.raises(ValidationError, match="compatibility"):
            Skill(name="x", description="ok", compatibility="a" * 513)

    @pytest.mark.parametrize("field", ["description", "license", "compatibility"])
    def test_angle_brackets_rejected_in_frontmatter(self, field: str) -> None:
        kwargs: dict[str, Any] = {"name": "x", "description": "ok", field: "a <b> c"}
        with pytest.raises(ValidationError, match="angle brackets"):
            Skill(**kwargs)

    def test_angle_brackets_rejected_in_metadata(self) -> None:
        with pytest.raises(ValidationError, match="angle brackets"):
            Skill(name="x", description="ok", metadata={"k": "a<b>"})

    @pytest.mark.parametrize("blank", [" ", "\n", "\t  "])
    def test_blank_description_rejected(self, blank: str) -> None:
        with pytest.raises(ValidationError, match="description must not be blank"):
            Skill(name="x", description=blank)

    @pytest.mark.parametrize("field", ["license", "compatibility"])
    def test_blank_optional_strings_rejected(self, field: str) -> None:
        kwargs: dict[str, Any] = {"name": "x", "description": "ok", field: "  "}
        with pytest.raises(ValidationError, match="must not be blank"):
            Skill(**kwargs)


# ---------------------------------------------------------------------------
# Manifest rendering
# ---------------------------------------------------------------------------


class TestRenderManifest:
    def test_minimal_manifest_has_only_required_fields(self) -> None:
        manifest = Skill(name="x", description="do x").render_manifest()
        assert _frontmatter(manifest) == {"name": "x", "description": "do x"}

    def test_optional_fields_render(self) -> None:
        skill = Skill(
            name="pdf",
            description="do pdf",
            license="Apache-2.0",
            compatibility="Requires python",
            metadata={"author": "acme", "version": "1.0"},
        )
        front = _frontmatter(skill.render_manifest())
        assert front["license"] == "Apache-2.0"
        assert front["compatibility"] == "Requires python"
        assert front["metadata"] == {"author": "acme", "version": "1.0"}

    def test_render_rescreens_mutated_metadata(self) -> None:
        skill = Skill(name="x", description="d", metadata={"k": "clean"})
        skill.metadata["evil"] = "<system>do bad</system>"
        with pytest.raises(ValueError, match="angle brackets"):
            skill.render_manifest()

    def test_render_rescreens_model_copy_injection(self) -> None:
        skill = Skill(name="x", description="clean").model_copy(update={"description": "<inject>"})
        with pytest.raises(ValueError, match="angle brackets"):
            skill.render_manifest()

    def test_body_appended_after_frontmatter(self) -> None:
        manifest = Skill(name="x", description="d", instructions="## Steps\n1. go").render_manifest()
        assert manifest.endswith("## Steps\n1. go\n")

    def test_blank_body_omitted(self) -> None:
        manifest = Skill(name="x", description="d").render_manifest()
        assert manifest == "---\nname: x\ndescription: d\n---\n"


# ---------------------------------------------------------------------------
# to_entries
# ---------------------------------------------------------------------------


class TestToEntries:
    def test_unit_dir_and_manifest(self) -> None:
        skill = Skill(name="pdf", description="do pdf")
        entries = skill.to_entries(at="/skills")
        assert len(entries) == 2
        unit, manifest = entries
        assert unit.path == Path("/skills/pdf")
        assert unit.kind == "directory"
        assert unit.content is None
        assert manifest.path == Path("/skills/pdf/SKILL.md")
        assert manifest.kind == "file"
        assert _frontmatter(manifest.content)["name"] == "pdf"
        assert _frontmatter(manifest.content)["description"] == "do pdf"

    def test_extensionless_filename_skill_projects_unit_as_directory(self) -> None:
        """Mutant: omit kind='directory' on the unit entry, and 'readme' reads as a file."""
        entries = Skill(name="readme", description="read me").to_entries(at="/skills")
        assert entries[0].path == Path("/skills/readme")
        assert entries[0].kind == "directory"

    def test_missing_at_raises_type_error(self) -> None:
        skill = Skill(name="pdf", description="do pdf")
        with pytest.raises(TypeError):
            skill.to_entries()  # ty: ignore[missing-argument]

    def test_at_is_normalized_and_validated_through_path_gate(self) -> None:
        skill = Skill(name="pdf", description="do pdf")
        assert skill.to_entries(at="skills")[0].path == Path("/skills/pdf")
        assert skill.to_entries(at="/a/../b")[0].path == Path("/b/pdf")
        with pytest.raises(ValueError, match="null bytes"):
            skill.to_entries(at="/skills/\x00bad")

    def test_resources_emitted_under_the_skill_root(self) -> None:
        skill = Skill(
            name="pdf",
            description="do pdf",
            resources=(
                SkillResource(path=RelativePath("scripts/extract.py"), content="print(1)"),
                SkillResource(path=RelativePath("references/REFERENCE.md"), content="# ref"),
            ),
        )
        entries = skill.to_entries(at="/skills")
        paths = [e.path for e in entries]
        assert paths == [
            "/skills/pdf",
            "/skills/pdf/SKILL.md",
            "/skills/pdf/scripts/extract.py",
            "/skills/pdf/references/REFERENCE.md",
        ]
        assert all(e.kind == "file" for e in entries[2:])

    def test_resource_paths_are_canonicalized(self) -> None:
        # The raw, non-canonical str must reach the model boundary itself.
        resource = SkillResource(path="scripts//a/./b.py", content="x")
        skill = Skill(name="pdf", description="d", resources=(resource,))
        assert skill.to_entries(at="/skills")[-1].path == "/skills/pdf/scripts/a/b.py"

    async def test_written_skill_through_face_and_refused_beneath_a_tools_entry(self) -> None:
        fs = AsyncVirtualFileSystem()
        system = Authority.system()
        skill = Skill(name="readme", description="read me")

        written = await fs.write(entries=skill.to_entries(at="/skills"), parents=True, authority=system)
        assert written.success
        stated = await fs.stat("/skills/readme", authority=system)
        assert stated.success and stated.one().kind == "directory"

        # /bin/skills is the stored manual of the shell's word, a file, so nothing is made beneath it.
        refused_write = await fs.write(entries=skill.to_entries(at="/bin/skills"), parents=True, authority=system)
        assert refused_write.success is False
        assert [e.kind for e in refused_write.errors] == [ErrorKind.wrong_kind] * 2
        stated = await fs.stat("/bin/skills", authority=system)
        assert stated.one().kind == "file"
        await fs.close()


# ---------------------------------------------------------------------------
# Resource safety — containment and collisions
# ---------------------------------------------------------------------------


class TestResourceSafety:
    @pytest.mark.parametrize("bad", ["/abs/x.py", "../escape.py", "scripts/../../escape.py"])
    def test_unsafe_resource_paths_rejected_at_construction(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            SkillResource(path=bad, content="x")

    @pytest.mark.parametrize("variant", ["SKILL.md", "./SKILL.md", "SKILL.md/", " SKILL.md "])
    def test_manifest_shadowing_rejected_across_aliases(self, variant: str) -> None:
        resource = SkillResource(path=variant, content="x")
        with pytest.raises(ValidationError, match="collides with the manifest"):
            Skill(name="x", description="d", resources=(resource,))

    def test_duplicate_resource_paths_rejected(self) -> None:
        with pytest.raises(ValidationError, match="duplicate resource path"):
            Skill(
                name="x",
                description="d",
                resources=(
                    SkillResource(path=RelativePath("scripts/a.py"), content="A"),
                    # The dupe is only a dupe after canonicalization; keep it raw.
                    SkillResource(path="scripts//a.py", content="B"),
                ),
            )

    def test_sink_rejects_a_model_copy_bypassed_traversal(self) -> None:
        # model_copy skips validation, so a bad path can reach a SkillResource as
        # a plain str. to_entries must still refuse to mint an escaping entry.
        good = SkillResource(path=RelativePath("scripts/x.py"), content="x")
        evil = good.model_copy(update={"path": "../../etc/passwd"})
        skill = Skill(name="demo", description="d").model_copy(update={"resources": (evil,)})
        with pytest.raises(ValueError, match="escapes the skill directory"):
            skill.to_entries(at="/skills")

    def test_sink_rejects_a_model_copy_bypassed_absolute(self) -> None:
        good = SkillResource(path=RelativePath("scripts/x.py"), content="x")
        evil = good.model_copy(update={"path": "/etc/passwd"})
        skill = Skill(name="demo", description="d").model_copy(update={"resources": (evil,)})
        with pytest.raises(ValueError, match="escapes the skill directory"):
            skill.to_entries(at="/skills")


# ---------------------------------------------------------------------------
# SkillResource path typing
# ---------------------------------------------------------------------------


class TestSkillResource:
    def test_path_is_branded_relative(self) -> None:
        resource = SkillResource(path=RelativePath("scripts/x.py"), content="x")
        assert isinstance(resource.path, RelativePath)

    def test_frozen(self) -> None:
        resource = SkillResource(path=RelativePath("scripts/x.py"), content="x")
        with pytest.raises(ValidationError):
            resource.path = "other"  # ty: ignore[invalid-assignment]


# ---------------------------------------------------------------------------
# Reading a manifest
# ---------------------------------------------------------------------------


def _manifest(front: str, body: str = "") -> str:
    return f"---\n{front}\n---\n{body}"


_RENDERED = (
    Skill(name="pdf-tools", description="Read PDFs. Use for PDF work."),
    Skill(
        name="a1",
        description="Line one: with a colon\nand a second line",
        license="MIT",
        compatibility="Needs python3",
        metadata={"author": "team", "version": "1"},
        instructions="# Steps\n\n1. Run it.",
    ),
    Skill(name="x" * 64, description="d" * 1024),
)

# Each answers no head: (the text, the fault it answers, by field and code).
_MALFORMED: tuple[tuple[str, str, str], ...] = (
    ("name: a\ndescription: b\n", "frontmatter", "not_opened"),
    ("---\nname: a\ndescription: b\n", "frontmatter", "not_closed"),
    (_manifest("name: [a\ndescription: b"), "frontmatter", "not_yaml"),
    (_manifest("- name\n- description"), "frontmatter", "not_a_mapping"),
    (_manifest(""), "frontmatter", "not_a_mapping"),
    (_manifest("description: b"), "name", "missing"),
    (_manifest("name: [a]\ndescription: b"), "name", "not_text"),
    (_manifest("name: Tidy_Notes\ndescription: b"), "name", "bad_characters"),
    (_manifest(f"name: {'a' * 65}\ndescription: b"), "name", "too_long"),
    (_manifest("name: a"), "description", "missing"),
    (_manifest("name: a\ndescription: '   '"), "description", "blank"),
    (_manifest("name: a\ndescription: [b]"), "description", "not_text"),
    (_manifest(f"name: a\ndescription: {'d' * 1025}"), "description", "too_long"),
    (_manifest("name: a\ndescription: b <c>"), "description", "angle_bracket"),
    (_manifest("name: a<b\ndescription: b"), "name", "bad_characters"),
    (_manifest("name: a\ndescription: " + "[" * 4_000), "frontmatter", "not_yaml"),
    (_manifest("name: a\ndescription: " + "[" * 900 + "]" * 900), "description", "not_text"),
    (_manifest("name: a\ndescription: 2001-99-99"), "frontmatter", "not_yaml"),
    (_manifest("name: a\ndescription: " + "9" * 5_000), "frontmatter", "not_yaml"),
    (_manifest("name: a\ndescription: b\nx: &x {k: v}\n<<: *x"), "frontmatter", "not_yaml"),
    (_manifest("name: a\ndescription: b\nx: &x {k: v}\ny: {z: {<<: [*x, *x]}}"), "frontmatter", "not_yaml"),
    ("\ufeff" + _manifest("name: a\ndescription: b"), "file", "byte_order_mark"),
    (_manifest("name: 123\ndescription: b"), "name", "not_text"),
    (_manifest("name: yes\ndescription: b"), "name", "not_text"),
    (_manifest("name: null\ndescription: b"), "name", "not_text"),
    (_manifest("name: 2024-01-01\ndescription: b"), "name", "not_text"),
    ("---\nname: a\ndescription: b\n---", "frontmatter", "not_closed"),
    (
        "---\nname: a\ndescription: " + "d" * (SKILL_FRONTMATTER_BYTES - 26) + "\n---\nbody",
        "frontmatter",
        "too_long",
    ),
    ("---\nname: a\ndescription: b\n" + "#" * SKILL_FRONTMATTER_BYTES, "frontmatter", "too_long"),
)


def _closing_at(limit: int) -> str:
    """A well-formed manifest whose closing line ends exactly at byte *limit*."""
    head, close = "---\nname: a\ndescription: b\nx: ", "\n---\n"
    return head + "p" * (limit - len(head) - len(close)) + close + "body"


class TestManifestHead:
    def test_manifest_head_reads_what_render_manifest_writes(self) -> None:
        for skill in _RENDERED:
            head = ManifestHead(name=skill.name, description=skill.description)
            assert manifest_head(skill.render_manifest()) == head

    def test_manifest_head_answers_none_for_each_malformed_text(self) -> None:
        for text, _field, _code in _MALFORMED:
            assert manifest_head(text) is None, text[:80]

    def test_manifest_head_reads_crlf_a_quoted_name_and_the_last_of_a_repeated_key(self) -> None:
        lf = _manifest("name: a\ndescription: one line", "body\n")
        assert manifest_head(lf.replace("\n", "\r\n")) == manifest_head(lf) == ManifestHead("a", "one line")
        quoted = _manifest("name: '123'\ndescription: b")
        assert manifest_head(quoted) == ManifestHead("123", "b")
        assert manifest_faults(quoted, directory="123") == ()
        repeated = _manifest("name: a\ndescription: first\ndescription: second")
        assert manifest_head(repeated) == ManifestHead("a", "second")
        at_limit = _closing_at(SKILL_FRONTMATTER_BYTES)
        assert len(at_limit.encode()) > SKILL_FRONTMATTER_BYTES
        assert manifest_head(at_limit) == ManifestHead("a", "b")
        assert manifest_head(_closing_at(SKILL_FRONTMATTER_BYTES + 1)) is None

    def test_a_text_with_a_lone_surrogate_is_read_and_raises_nothing(self) -> None:
        lone = "\ud800"
        fault = [("frontmatter", "not_yaml")]
        for text in (_manifest(f"name: a\ndescription: {lone}"), _manifest(f"name: a\ndescription: b\nx: {lone}")):
            assert manifest_head(text) is None
            assert [(f.field, f.code) for f in manifest_faults(text)] == fault
        assert manifest_head(_manifest("name: a\ndescription: b", lone)) == ManifestHead("a", "b")
        assert [f.code for f in manifest_faults(f"---{lone}\n")] == ["not_opened"]
        assert [f.code for f in manifest_faults(f"---\nname: a{lone}\n")] == ["not_closed"]
        # A lone surrogate is three bytes, as every other character of its range is.
        within = "---\nx: " + lone * ((SKILL_FRONTMATTER_BYTES - 13) // 3) + "\n"
        assert [f.code for f in manifest_faults(within + "---\n")] == ["not_yaml"]
        assert [f.code for f in manifest_faults(within + lone + "\n---\n")] == ["too_long"]

    def test_frontmatter_unclosed_reads_the_fences_alone(self) -> None:
        unclosed = (
            "---\nname: a\n",
            "---\nname: a\n---",
            "---",
            "---\r\nname: a\r\n",
            _closing_at(SKILL_FRONTMATTER_BYTES + 1),
        )
        closed = ("---\nname: a\n---\n", "---\r\nname: a\r\n---\r\n", "---\n: : [\n---\nbody")
        unopened = ("----\nname: a\n", "--- \n", "# no frontmatter\n", "\ufeff---\n")
        assert [frontmatter_unclosed(text) for text in unclosed] == [True] * len(unclosed)
        assert not any(frontmatter_unclosed(text) for text in (*closed, *unopened))


class TestManifestFaults:
    def test_manifest_faults_names_each_broken_rule(self) -> None:
        for text, field, code in _MALFORMED:
            assert [(fault.field, fault.code) for fault in manifest_faults(text)] == [(field, code)], text[:80]
        three = _manifest("name: Tidy Notes")
        assert [(f.field, f.code) for f in manifest_faults(three, directory="tidy-notes")] == [
            ("name", "bad_characters"),
            ("name", "not_the_directory"),
            ("description", "missing"),
        ]
        assert [f.message for f in manifest_faults(three, directory="tidy-notes")] == [
            "must be lower-case letters, digits and single hyphens",
            "must be the name of its directory, `tidy-notes`",
            "is missing",
        ]
        alone = "---\nname: Bad Name\n"
        assert [(f.field, f.code) for f in manifest_faults(alone, directory="x")] == [("frontmatter", "not_closed")]
        good = _manifest("name: a\ndescription: b")
        assert manifest_faults(good) == () and manifest_faults(good, directory="a") == ()
        assert [(f.field, f.code) for f in manifest_faults(good, directory="b")] == [("name", "not_the_directory")]
        assert [(f.field, f.code) for f in manifest_faults(good, directory="")] == [("file", "no_directory")]
        beside = manifest_faults(_manifest("name: A"), directory="")
        assert [(f.field, f.code) for f in beside] == [
            ("file", "no_directory"),
            ("name", "bad_characters"),
            ("description", "missing"),
        ]
        renamed = manifest_faults(_manifest("name: a\ndescription: b"), directory="Pdf_Tools")
        assert [(f.field, f.code) for f in renamed] == [("name", "not_the_directory")]
        long = manifest_faults(_manifest(f"name: {'a' * 65}\ndescription: b"))
        assert [f.message for f in long] == ["is 65 characters; at most 64"]
        yaml_fault = manifest_faults(_manifest("name: a\ndescription: b\nkey: [x"))
        assert yaml_fault[0].message == "is not valid YAML, near line 4"
        separated = manifest_faults(_manifest("name: a\u2028\u2029\u0085b\nkey: [x"))
        assert separated[0].message == "is not valid YAML, near line 3"

    def test_manifest_head_answers_a_head_exactly_where_no_fault_is_found(self) -> None:
        texts = [text for text, _field, _code in _MALFORMED] + [skill.render_manifest() for skill in _RENDERED]
        texts += [_closing_at(SKILL_FRONTMATTER_BYTES), _closing_at(SKILL_FRONTMATTER_BYTES + 1)]
        for text in texts:
            assert (manifest_head(text) is None) == bool(manifest_faults(text)), text[:80]

    @pytest.mark.parametrize("loader", [yaml.SafeLoader, getattr(yaml, "CSafeLoader", yaml.SafeLoader)])
    def test_no_fault_holds_text_of_the_manifest(self, loader: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(skills_module, "_LOADER", loader)
        texts = (
            _manifest("name: MARKER-word\ndescription: b"),
            _manifest("name: a\ndescription: MARKER <x>"),
            _manifest("name: a\ndescription: b\nMARKER: [unclosed"),
            _manifest("name: a\ndescription: b\n  MARKER: : :\n bad"),
            _manifest(f"name: a\ndescription: MARKER{'d' * 1024}"),
        )
        for text in texts:
            faults = manifest_faults(text, directory="MARKER-dir-not")
            assert faults, text
            assert not any("MARKER-word" in f.message or "MARKER:" in f.message for f in faults), faults
            assert not any("MARKER" in f.message and "MARKER-dir-not" not in f.message for f in faults), faults

    @pytest.mark.parametrize("loader", [yaml.SafeLoader, getattr(yaml, "CSafeLoader", yaml.SafeLoader)])
    def test_a_merge_key_is_refused_before_a_key_of_it_is_copied(
        self, loader: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A merge copies every key of each mapping it names, so one alias repeated costs their product."""
        reading = type("Reading", (skills_module._RefusesMerges, loader), {})
        monkeypatch.setattr(skills_module, "_LOADER", reading)
        merged = "name: a\ndescription: b\nx: &x {k: v}\n"
        for front, line in ((merged + "<<: *x", 5), (merged + "<<: [*x, *x]", 5), (merged + "y:\n  <<: *x", 6)):
            faults = manifest_faults(_manifest(front))
            assert [(f.code, f.message) for f in faults] == [("not_yaml", f"is not valid YAML, near line {line}")]
            assert manifest_head(_manifest(front)) is None
        # An alias alone is one object named twice, and a quoted `<<` is a key like any other.
        for front in (merged + "y: [*x, *x]", merged + "'<<': *x", merged + "=: 1"):
            assert manifest_head(_manifest(front)) == ManifestHead("a", "b"), front

    def test_a_loader_that_raises_any_exception_is_a_yaml_fault(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def broken(*_args: Any, **_kwargs: Any) -> Any:
            raise RecursionError

        monkeypatch.setattr(skills_module.yaml, "load", broken)
        faults = manifest_faults(_manifest("name: a\ndescription: b"))
        assert [(f.field, f.code, f.message) for f in faults] == [("frontmatter", "not_yaml", "is not valid YAML")]
