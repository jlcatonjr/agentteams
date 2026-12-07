"""collab-watch notice drafts: the allowlists, the reference and mention checks, and the read-only files.

No network: nothing here sends. The send verb is tested in ``test_collab_watch_send.py``.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

import jsonschema
import pytest

from agentteams.collab_watch import cli as cwcli
from agentteams.collab_watch import config as cwc
from agentteams.collab_watch import drafts
from tests._collab_watch_fakes import COAUTHOR, TEAM, UP, raw_config

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "agentteams" / "schemas"
                     / "collab-watch-config.schema.json").read_text(encoding="utf-8"))
OTHER = "octo-other"
TARGET = {"repo": UP, "kind": "pull", "number": 19}


def policy(tmp_path: Path, **over) -> dict:
    """A raw config with a notice-draft policy: one pull request and one issue, one recipient."""
    keys = {"allowed_targets": [{"repo": UP, "kind": "pull", "number": 19},
                                {"repo": TEAM, "kind": "issue", "number": 7}],
            "allowed_recipients": [COAUTHOR], "drafts_dir": str(tmp_path / "drafts"),
            "governance_dir": str(tmp_path / "gov")}
    return raw_config(**(keys | over))


def cfg_for(tmp_path: Path, **over) -> dict:
    return cwc.validate_config(policy(tmp_path, **over))


# ------------------------------------------------------------------------------------------------------------- config
def test_the_new_keys_are_optional_and_existing_configs_stay_valid() -> None:
    cfg = cwc.validate_config(raw_config())
    assert cfg["allowed_targets"] == [] and cfg["allowed_recipients"] == []
    assert cfg["drafts_dir"] is None and cfg["governance_dir"] is None
    assert not list(jsonschema.Draft7Validator(SCHEMA).iter_errors(raw_config()))


def test_the_schema_and_the_validator_accept_a_send_policy(tmp_path: Path) -> None:
    doc = policy(tmp_path)
    assert cwc.validate_config(doc)["allowed_targets"][0] == {"repo": UP, "kind": "pull", "number": 19}
    assert not list(jsonschema.Draft7Validator(SCHEMA).iter_errors(doc))


@pytest.mark.parametrize("over", [
    {"allowed_targets": [{"repo": UP, "kind": "discussion", "number": 1}]},
    {"allowed_targets": [{"repo": UP, "kind": "pull", "number": 0}]},
    {"allowed_targets": [{"repo": UP, "kind": "pull"}]},
    {"allowed_targets": [{"repo": UP, "kind": "pull", "number": 1, "extra": 1}]},
    {"allowed_recipients": ["bad login!"]},
    {"drafts_dir": "relative/dir"},
    {"governance_dir": "relative"},
])
def test_the_schema_and_the_validator_refuse_the_same_send_policies(tmp_path: Path, over: dict) -> None:
    doc = policy(tmp_path) | over
    with pytest.raises(cwc.ConfigError):
        cwc.validate_config(doc)
    assert list(jsonschema.Draft7Validator(SCHEMA).iter_errors(doc))


# ------------------------------------------------------------------------------------------------------- check_draft
def test_check_draft_accepts_an_allowed_draft(tmp_path: Path) -> None:
    """Negative control: a draft inside every allowlist, with its own references, passes."""
    body = (f"Hi @{COAUTHOR}: {UP}#19 is merged, see https://github.com/{UP}/pull/19#issuecomment-1 and #19. "
            f"Mail me at someone@example.com.")
    drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)


def test_check_draft_refuses_a_target_not_in_allowed_targets(tmp_path: Path) -> None:
    with pytest.raises(drafts.DraftError, match="allowed_targets"):
        drafts.check_draft(cfg_for(tmp_path), {"repo": UP, "kind": "pull", "number": 20}, [COAUTHOR], "hello")
    with pytest.raises(drafts.DraftError, match="allowed_targets"):   # the right number, the wrong kind
        drafts.check_draft(cfg_for(tmp_path), {"repo": UP, "kind": "issue", "number": 19}, [COAUTHOR], "hello")


def test_check_draft_refuses_a_recipient_not_in_allowed_recipients(tmp_path: Path) -> None:
    with pytest.raises(drafts.DraftError, match="allowed_recipients"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [OTHER], "hello")


@pytest.mark.parametrize("body", [
    f"cc @{OTHER}", f"(@{OTHER})", f"`@{OTHER}`", f"@{OTHER.upper()}x", "@octo-org/team-a please look",
    f"&#64;{OTHER}", f"hi\n@{OTHER}",
])
def test_check_draft_refuses_a_mention_of_anyone_not_a_recipient(tmp_path: Path, body: str) -> None:
    cfg = cfg_for(tmp_path, allowed_recipients=[COAUTHOR, OTHER])
    with pytest.raises(drafts.DraftError, match="mention"):
        drafts.check_draft(cfg, TARGET, [COAUTHOR], body)   # OTHER is allowed, but not a recipient of this draft


@pytest.mark.parametrize("body", ["see #19", f"see {UP}#19", "fixes GH-19", "a1#20 is not a reference",
                                  f"{UP}#19, then #19.", f"see {TEAM}#7"])
def test_check_draft_accepts_a_short_reference_to_an_allowed_target(tmp_path: Path, body: str) -> None:
    """Positive controls: ``#19`` and ``owner/repo#19`` name an allowed target; a word character glued to ``#``
    makes no reference."""
    drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)


def test_check_draft_refuses_a_recipient_named_twice(tmp_path: Path) -> None:
    with pytest.raises(drafts.DraftError, match="twice"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR, COAUTHOR.upper()], "hello")


def test_check_draft_matches_mentions_case_insensitively(tmp_path: Path) -> None:
    drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"hi @{COAUTHOR.upper()}")


@pytest.mark.parametrize("body", [
    f"see {UP}#20", "see octo-org/elsewhere#19", f"see {UP}@0123abcd", "see #20", "fixes GH-3",
    f"x{UP}#20", "&#35;20", "x-#12", "a/#12", "(#12)", "&#x23;12", "%2312",
])
def test_check_draft_refuses_a_short_reference_outside_the_targets(tmp_path: Path, body: str) -> None:
    with pytest.raises(drafts.DraftError, match="references"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)


@pytest.mark.parametrize("url", [
    f"https://github.com/{UP}/pull/20",
    "https://github.com/octo-org/elsewhere/issues/19",
    f"HTTPS://WWW.GITHUB.COM/{UP.upper()}/PULL/20",
    f"http://www.github.com/{UP}/issues/20/",
    f"github.com/{UP}/pull/20/files#diff-1",
    f"<https://github.com/{UP}/pulls/20?x=1>",
    f"ftp://github.com//{UP}//issues//20",
    f"https://github.com/{UP}/discussions/20",
    f"[here](https://github.com/{TEAM}/issues/8#issuecomment-5)",
    # Exactly an allowed target's page or nothing: an allowed target's other pages and every other host refuse.
    f"https://github.com/{UP}/pull/19/files",
    f"https://github.com/{UP}/pull/19?diff=split",
    f"https://api.github.com/repos/{UP}/issues/19",
    f"https://api.github.com/{UP}/pull/19",
    f"https://evil.github.com/{UP}/pull/19",
    f"https://gist.github.com/{COAUTHOR}/abc",
    "https://github.com/octo-org",
    "github.com",
    # Percent-encoded and HTML-encoded forms are decoded before matching.
    f"https://github%2Ecom/{UP}/pull/20",
    "https://github.com/octo-org%2Fexample/pull/20",
    f"https%3A%2F%2Fgithub.com%2F{UP.replace('/', '%2F')}%2Fpull%2F20",
    f"https://github&#46;com/{UP}/pull/20",
    f"https://github.com/{UP}/pull/%32%30",
])
def test_check_draft_refuses_a_url_reference_outside_the_targets(tmp_path: Path, url: str) -> None:
    """IM open item 3 and send-impl 4: any github.com URL that isn't exactly an allowed target's page refuses.

    An HTML-encoded form may be refused first as the bare reference its ``&#NN;`` spells, which is refused too.
    """
    with pytest.raises(drafts.DraftError, match="links to|references"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"see {url}")


@pytest.mark.parametrize("url", [f"https://WWW.GitHub.com/{UP}/PULL/19#r1", f"github.com/{TEAM}/issues/7/",
                                 f"(https://github.com/{UP}/pull/19).", f"https://github.com/{UP}/pull/19#issuecomment-1"])
def test_check_draft_accepts_a_url_reference_to_an_allowed_target(tmp_path: Path, url: str) -> None:
    drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"see {url}")


@pytest.mark.parametrize("body", [
    "[the issue](/octo-org/example/issues/20)",
    "[x](//evil.example/path)",
    "[x](https:/octo-org/example/issues/20)",
    "[x](https:\\\\evil.example)",
    "[x](../pull/20)",
    "[x](20)",
    "[x]()",
    "[x]( </octo-org/example/issues/20> )",
    "[x][r]\n\n[r]: /octo-org/example/issues/20",
    "text\n   [r]: <../issues/20>",
    '<a href="/octo-org/example/issues/20">x</a>',
    "<a href=/x>x</a>",
    "<A HREF='../pull/20'>x</A>",
    '<a title="t" href="20">x</a>',
    "<img src=//evil.example/x.png>",
    # A '>' inside a quoted value doesn't end the tag; nested definitions, every srcset candidate (review of #689).
    '<a title="a>b" href="/octo-org/example/issues/20">x</a>',
    "<a title='>' href=../pull/20>x</a>",
    "[x][r]\n\n> [r]: /octo-org/example/issues/20",
    "- [r]: ../pull/20",
    "[a\nb]: /octo-org/example/issues/20",
    "[a\\]b]: /octo-org/example/issues/20",
    "[r]:\n  /octo-org/example/issues/20",
    '<img srcset="https://example.com/a.png 1x, /b.png 2x">',
    '<a href="/octo-org/example/issues/20"',
    # Neither reading depends on html.parser's comment or raw-text handling (second review of #689).
    '<!-- x --!><a title=">" href="/octo-org/example/issues/20">x</a>',
    '<!--><a title=">" href="/octo-org/example/issues/20">x</a>',
    '<xmp><a title=">" href="/octo-org/example/issues/20">x</a></xmp>',
    '<style><a title="a>" href="/x"></style>',
    '<img src="https://example.com/a.png" srcset="/b.png 2x">',
    # Encoded forms are decoded before matching, like the reference checks.
    "[x](&#x2F;octo-org/example/issues/20)",
    "[x](%2Focto-org/example/issues/20)",
])
def test_check_draft_refuses_a_link_target_that_is_not_absolute(tmp_path: Path, body: str) -> None:
    """#681: GitHub resolves a relative link target against the comment's page, past the github.com URL check."""
    with pytest.raises(drafts.DraftError, match="isn't an absolute URL"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"see {body}")


@pytest.mark.parametrize("body", [
    "[docs](https://example.com/guide)", f"[the PR](https://github.com/{UP}/pull/19)", "[below](#details)",
    "[mail](mailto:someone@example.com)", '<a href="https://example.com/x">x</a>', "[r]: https://example.com/r",
    '<img srcset="https://example.com/a.png 1x, https://example.com/b.png 2x">', '<a title="a>b" href="https://e.com">',
    "a path like /usr/local/bin in prose", "data = 5 and src = 3, which are not tags",
])
def test_check_draft_accepts_absolute_and_fragment_link_targets(tmp_path: Path, body: str) -> None:
    drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"see {body}")


def test_check_draft_refuses_a_body_the_content_scanner_flags(tmp_path: Path) -> None:
    token = "ghp_" + "a" * 36   # built at runtime: no literal credential in this file
    with pytest.raises(drafts.DraftError, match="content scanner"):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"the token is {token}")


@pytest.mark.parametrize("body", ["a\u202eb", "a\x07b", "", "   "])
def test_check_draft_refuses_control_characters_and_empty_bodies(tmp_path: Path, body: str) -> None:
    with pytest.raises(drafts.DraftError):
        drafts.check_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)


# -------------------------------------------------------------------------------------------------------- write_draft
def test_write_draft_writes_a_read_only_body_and_metadata(tmp_path: Path) -> None:
    body = f"Hi @{COAUTHOR}, {UP}#19 merged."
    meta_path = drafts.write_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)
    digest = drafts.clearance_digest(TARGET, [COAUTHOR], body.encode())
    meta = json.loads(meta_path.read_text())
    assert meta["body_sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert meta["clearance_sha256"] == digest and meta["clearance_id"] == f"collab-send:{digest}"
    assert meta_path.name == f"{digest}.json"
    assert meta["target"] == TARGET and meta["recipients"] == [COAUTHOR]
    body_path = meta_path.parent / meta["body_file"]
    assert body_path.read_text() == body
    for p in (body_path, meta_path):
        assert stat.S_IMODE(os.lstat(p).st_mode) == 0o400
    assert stat.S_IMODE(os.lstat(meta_path.parent).st_mode) == 0o700
    with pytest.raises(drafts.DraftError, match="already exists"):
        drafts.write_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], body)


def test_the_clearance_digest_covers_the_target_and_the_recipients() -> None:
    """Send-impl 2: the same body to another target, or to other recipients, needs another clearance."""
    base = drafts.clearance_digest(TARGET, [COAUTHOR], b"hello")
    assert drafts.clearance_digest(dict(TARGET, number=20), [COAUTHOR], b"hello") != base
    assert drafts.clearance_digest(dict(TARGET, repo=TEAM), [COAUTHOR], b"hello") != base
    assert drafts.clearance_digest(dict(TARGET, kind="issue"), [COAUTHOR], b"hello") != base
    assert drafts.clearance_digest(TARGET, [OTHER], b"hello") != base
    assert drafts.clearance_digest(TARGET, [COAUTHOR], b"hello!") != base


def test_the_clearance_digest_ignores_case_and_order() -> None:
    """Negative control: GitHub's case-insensitive names and the recipients' order don't change the clearance."""
    base = drafts.clearance_digest(TARGET, [COAUTHOR], b"hello")
    assert drafts.clearance_digest(dict(TARGET, repo=UP.upper()), [COAUTHOR.upper()], b"hello") == base
    assert drafts.clearance_digest(TARGET, [OTHER, COAUTHOR], b"x") == drafts.clearance_digest(TARGET, [COAUTHOR, OTHER],
                                                                                             b"x")


@pytest.mark.parametrize("edit", [{"version": True}, {"target": dict(TARGET, number=20)},
                                  {"recipients": [OTHER]}])
def test_load_draft_refuses_edited_metadata(tmp_path: Path, edit: dict) -> None:
    cfg = cfg_for(tmp_path, allowed_recipients=[COAUTHOR, OTHER])
    meta_path = drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")
    meta = json.loads(meta_path.read_text()) | edit
    os.chmod(meta_path, 0o600)
    meta_path.write_text(json.dumps(meta))
    with pytest.raises(drafts.DraftError):
        drafts.load_draft(cfg, meta_path)


def test_write_draft_writes_nothing_when_refused(tmp_path: Path) -> None:
    with pytest.raises(drafts.DraftError):
        drafts.write_draft(cfg_for(tmp_path), TARGET, [COAUTHOR], f"cc @{OTHER}")
    assert not (tmp_path / "drafts").exists()


def test_write_draft_needs_a_drafts_dir(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    cfg["drafts_dir"] = None
    with pytest.raises(drafts.DraftError, match="drafts_dir"):
        drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")


def test_load_draft_refuses_an_edited_body(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    meta_path = drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")
    assert drafts.load_draft(cfg, meta_path)[1:] == ("hello", b"hello")   # negative control
    body_path = meta_path.with_suffix(".body")
    os.chmod(body_path, 0o600)
    body_path.write_text("hello, edited")
    with pytest.raises(drafts.DraftError, match="sha256"):
        drafts.load_draft(cfg, meta_path)


def test_load_draft_does_not_follow_a_symlinked_body(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    meta_path = drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")
    body_path = meta_path.with_suffix(".body")
    elsewhere = tmp_path / "elsewhere.md"
    elsewhere.write_text("hello")
    body_path.unlink()
    body_path.symlink_to(elsewhere)   # same bytes, so only the no-follow read refuses it
    with pytest.raises(drafts.DraftError, match="can't be read"):
        drafts.load_draft(cfg, meta_path)


def test_load_draft_refuses_metadata_outside_the_drafts_dir(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    meta_path = drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")
    copy = tmp_path / meta_path.name
    copy.write_bytes(meta_path.read_bytes())
    with pytest.raises(drafts.DraftError, match="drafts_dir"):
        drafts.load_draft(cfg, copy)


def test_load_draft_rechecks_the_policy(tmp_path: Path) -> None:
    """A target removed from the config after drafting is refused at send time."""
    cfg = cfg_for(tmp_path)
    meta_path = drafts.write_draft(cfg, TARGET, [COAUTHOR], "hello")
    cfg["allowed_targets"] = [t for t in cfg["allowed_targets"] if t["number"] != 19]
    with pytest.raises(drafts.DraftError, match="allowed_targets"):
        drafts.load_draft(cfg, meta_path)


# ---------------------------------------------------------------------------------------------------------------- CLI
def test_the_draft_command_writes_a_draft(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    conf = tmp_path / "config.json"
    conf.write_text(json.dumps(policy(tmp_path)))
    body = tmp_path / "body.md"
    body.write_text(f"Hi @{COAUTHOR}")
    argv = ["--config", str(conf), "draft", "--repo", UP, "--kind", "pull", "--number", "19",
            "--recipient", COAUTHOR, "--body-file", str(body)]
    assert cwcli.main(argv) == 0
    assert "draft written" in capsys.readouterr().out
    body.write_text(f"Hi @{OTHER}")
    assert cwcli.main(argv) == 2
