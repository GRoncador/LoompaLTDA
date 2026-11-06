"""Plan 27.3.1: a factory talks to `origin` only as its `git.remote` says, and fetches the base
before a story's worktree is made, telling the founder when `origin` moved ahead."""

from pathlib import Path

import pytest

from conftest import git
from loompa.config.schema import LoompaConfig
from loompa.worktrees import WorktreeManager
from test_engine import factory  # noqa: F401


def _with_origin(repo: Path, tmp_path: Path) -> Path:
    bare = tmp_path / "origin.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    git("remote", "add", "origin", str(bare), cwd=repo)
    git("push", "-q", "origin", "main", cwd=repo)
    return bare


def _commit_on_origin(bare: Path, tmp_path: Path, name: str) -> None:
    other = tmp_path / f"clone-{name}"
    git("clone", "-q", str(bare), str(other), cwd=tmp_path)
    (other / f"{name}.txt").write_text(name)
    git("add", ".", cwd=other)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name, cwd=other)
    git("push", "-q", "origin", "main", cwd=other)


def test_the_default_is_local():
    assert LoompaConfig().git.remote == "local"
    assert LoompaConfig().git.fetch is True


def test_fetch_counts_what_origin_has_and_never_moves_the_local_base(git_repo, tmp_path):
    wm = WorktreeManager(git_repo)
    assert wm.fetch_base("main") is None  # no origin: nothing to do
    bare = _with_origin(git_repo, tmp_path)
    assert wm.fetch_base("main") == (0, 0)
    head = git("rev-parse", "main", cwd=git_repo)
    _commit_on_origin(bare, tmp_path, "a")
    assert wm.fetch_base("main") == (1, 0)
    assert git("rev-parse", "main", cwd=git_repo) == head


def test_push_base_is_the_deployers_and_never_forced(git_repo, tmp_path):
    bare = _with_origin(git_repo, tmp_path)
    wm = WorktreeManager(git_repo).as_role("deployer")
    (git_repo / "b.txt").write_text("b")
    git("add", ".", cwd=git_repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "b", cwd=git_repo)
    assert wm.push_base("main")
    assert git("rev-parse", "main", cwd=bare) == git("rev-parse", "main", cwd=git_repo)
    _commit_on_origin(bare, tmp_path, "c")
    (git_repo / "d.txt").write_text("d")
    git("add", ".", cwd=git_repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "d", cwd=git_repo)
    assert not wm.push_base("main")  # origin moved: refused, not overwritten


async def test_a_delivery_opens_no_pr_unless_the_factory_asked(factory, monkeypatch):
    from loompa.agents import DeployerAgent
    from loompa.engine.state import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    wt = ctx.worktrees.create("S-101", title="PR")
    calls: list[str] = []
    monkeypatch.setattr(
        type(ctx.worktrees), "open_pull_request", lambda self, wt, **kw: calls.append(wt.branch)
    )
    state = StoryState(story_id="S-101", title="PR")
    deployer = DeployerAgent(ctx)
    assert deployer._maybe_open_pr(state, wt) is None and not calls
    ctx.config.git.remote = "pull_request"
    deployer._maybe_open_pr(state, wt)
    assert calls == [wt.branch]
    ctx.close()


async def test_a_merge_pushes_the_base_only_in_push_mode(factory, tmp_path):
    from loompa.agents import DeployerAgent
    from loompa.engine.state import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    bare = _with_origin(ctx.root, tmp_path)
    deployer = DeployerAgent(ctx)
    for sid, mode in (("S-102", "local"), ("S-103", "push")):
        ctx.config.git.remote = mode
        wt = ctx.worktrees.create(sid, title=sid)
        (wt.path / f"{sid}.txt").write_text(sid)
        deployer.git.commit_all(wt, f"feat: {sid}")
        deployer.merge(StoryState(story_id=sid, title=sid), wt)
        pushed = git("rev-parse", "main", cwd=bare) == git("rev-parse", "main", cwd=ctx.root)
        assert pushed == (mode == "push")
    ctx.close()


async def test_origin_ahead_is_told_once_per_new_commit_there(factory, tmp_path):
    from loompa.engine import graph
    from loompa.engine.state import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    bare = _with_origin(ctx.root, tmp_path)
    notes: list[str] = []
    ctx.inbox = lambda msg: notes.append(msg.title) or msg  # type: ignore[method-assign]
    graph._check_origin(ctx, StoryState(story_id="S-104", title="x"))
    assert not notes  # in step with origin
    _commit_on_origin(bare, tmp_path, "e")
    for sid in ("S-105", "S-106"):
        graph._check_origin(ctx, StoryState(story_id=sid, title="x"))
    assert len(notes) == 1
    ctx.config.git.fetch = False
    _commit_on_origin(bare, tmp_path, "f")
    graph._check_origin(ctx, StoryState(story_id="S-107", title="x"))
    assert len(notes) == 1
    ctx.close()


def test_a_merge_never_switches_the_founders_branch(git_repo):
    """Plan 27.3.11 (B11): `git checkout <base>` switched the founder's branch under him."""
    from loompa.worktrees import MainCheckoutBusy

    root = WorktreeManager(git_repo).as_role("deployer")
    wt = root.create("S-301", title="aside")
    (wt.path / "story.txt").write_text("story\n")
    root.commit_all(wt, "feat: story")
    git("checkout", "-q", "-b", "founder-work", cwd=git_repo)
    (git_repo / "mine.txt").write_text("mine, not saved\n")
    sha = root.merge_into_base(wt)
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=git_repo) == "founder-work"
    assert (git_repo / "mine.txt").read_text() == "mine, not saved\n"
    assert git("rev-parse", "--short", "main", cwd=git_repo) == sha
    assert "story.txt" in git("ls-tree", "--name-only", "main", cwd=git_repo)
    assert not (git_repo / "story.txt").exists()  # his checkout is untouched
    assert root.commit_records(["mine.txt"], message="records") is None  # not on his branch

    git("checkout", "-q", "main", cwd=git_repo)
    wt2 = root.create("S-302", title="busy")
    (wt2.path / "story.txt").write_text("changed by the story\n")
    root.commit_all(wt2, "feat: story 2")
    (git_repo / "story.txt").write_text("the founder's edit\n")
    with pytest.raises(MainCheckoutBusy) as exc:
        root.merge_into_base(wt2)
    assert exc.value.files == ["story.txt"]
    assert (git_repo / "story.txt").read_text() == "the founder's edit\n"
