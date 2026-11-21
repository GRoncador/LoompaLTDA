from pathlib import Path

import pytest

from conftest import git
from loompa.worktrees import GitAuthorityError, GitError, WorktreeManager
from loompa.worktrees.manager import default_worktrees_dir
from test_engine import factory  # noqa: F401


def test_worktree_lifecycle(git_repo: Path):
    wm = WorktreeManager(git_repo)
    assert wm.default_branch() == "main"
    wt = wm.create("S-001", title="Login page")
    assert wt.path == default_worktrees_dir(git_repo) / "S-001"
    assert git_repo.resolve() not in wt.path.parents  # outside the repo (see below)
    assert wt.branch == "loompa/s-001-login-page" and wt.path.is_dir()
    assert wm.create("S-001", title="Login page").branch == wt.branch  # idempotent
    (wt.path / "feature.py").write_text("x = 1\n")
    assert wm.status(wt) == ["?? feature.py"]
    res = wm.commit_all(wt, "feat: add feature")
    assert res is not None and res.files == 1
    assert wm.commit_all(wt, "noop") is None
    assert wm.log(wt) and "feat: add feature" in wm.log(wt)[0]
    assert "feature.py" in wm.diff_stat(wt) and "+x = 1" in wm.diff(wt)
    assert not (git_repo / "feature.py").exists()  # root untouched
    assert [w.story_id for w in wm.list()] == ["S-001"]
    assert not wm.has_conflicts_with_base(wt)
    deployer = wm.as_role("deployer")
    assert deployer.rebase_on_base(wt)
    sha = deployer.merge_into_base(wt)
    assert sha and (git_repo / "feature.py").exists()
    assert deployer.remove("S-001", delete_branch=True)
    assert not wt.path.exists() and wm.list() == []
    assert wm.remove("S-001") is False


def test_conflict_detection(git_repo: Path):
    wm = WorktreeManager(git_repo)
    wt = wm.create("S-002")
    (wt.path / "README.md").write_text("# story version\n")
    wm.commit_all(wt, "docs: story")
    (git_repo / "README.md").write_text("# main version\n")
    wm.git("add", "-A")
    wm.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "docs: main")
    assert wm.has_conflicts_with_base(wt)
    assert wm.as_role("deployer").rebase_on_base(wt) is False
    assert "docs: story" in wm.log(wt)[0]  # rebase aborted cleanly


def test_the_default_branch_follows_a_rename_and_origins_head(git_repo: Path, tmp_path: Path):
    """It is remembered between calls, and a change of the refs it depends on is seen."""
    wm = WorktreeManager(git_repo)
    assert wm.default_branch() == "main"
    git("branch", "-m", "main", "trunk", cwd=git_repo)
    assert wm.default_branch() == "trunk"  # no main/master/develop: the checked-out branch
    git("branch", "master", cwd=git_repo)
    assert wm.default_branch() == "master"
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    git("remote", "add", "origin", str(remote), cwd=git_repo)
    git("push", "-q", "origin", "trunk", cwd=git_repo)
    git("remote", "set-head", "origin", "trunk", cwd=git_repo)
    assert wm.default_branch() == "trunk"
    wt = wm.create("S-001")
    assert wm.get("S-001").branch == wt.branch == "loompa/s-001"


def test_create_requires_commits(tmp_path: Path):
    repo = tmp_path / "empty"
    repo.mkdir()
    WorktreeManager(repo).git("init", "-q", "-b", "main")
    with pytest.raises(GitError, match="primeiro commit"):
        WorktreeManager(repo).create("S-1")


@pytest.mark.parametrize("role", [None, "worker", "product_owner", "master", "inspector", "kaizen"])
def test_only_the_deployer_may_change_shared_history(git_repo: Path, role: str | None):
    root = WorktreeManager(git_repo)
    wm = root.as_role(role) if role else root
    wt = root.create("S-003", title="Guarded")
    (wt.path / "guarded.py").write_text("x = 1\n")
    assert wm.commit_all(wt, "feat: inside the story branch") is not None  # ordinary work is fine
    head = root.git("rev-parse", "HEAD")

    with pytest.raises(GitAuthorityError, match="Deployer"):
        wm.merge_into_base(wt)
    with pytest.raises(GitAuthorityError):
        wm.rebase_on_base(wt)
    with pytest.raises(GitAuthorityError):
        wm.open_pull_request(wt, title="t", body="b")
    # the raw escape hatch is guarded too, however the flags are spelled
    for args in (
        ("merge", wt.branch),
        ("-c", "user.name=x", "merge", wt.branch),
        ("push", "origin", wt.branch),
        ("rebase", "main"),
        ("checkout", "main"),
        ("reset", "--hard", "HEAD~1"),
        ("branch", "-D", wt.branch),
        ("-C", str(git_repo), "push"),
    ):
        with pytest.raises(GitAuthorityError):
            wm.git(*args, cwd=wt.path)
    with pytest.raises(GitAuthorityError):
        wm.remove("S-003", delete_branch=True)

    assert root.git("rev-parse", "HEAD") == head  # nothing moved
    assert not (git_repo / "guarded.py").exists()
    assert wt.path.is_dir() and root.git("branch", "--list", wt.branch)

    # the Deployer can, and roles cannot borrow its view by name alone on another manager
    assert root.as_role("deployer").merge_into_base(wt)
    assert (git_repo / "guarded.py").exists()
    assert root.actor is None


def test_read_only_git_stays_open_to_everyone(git_repo: Path):
    wm = WorktreeManager(git_repo).as_role("worker")
    wt = wm.create("S-004")
    assert wm.status(wt) == [] and wm.default_branch() == "main"
    assert wm.git("log", "--oneline", "-1", cwd=wt.path)
    assert wm.git("branch", "--list")  # listing branches is not deleting them
    assert wm.remove("S-004")


async def test_agents_reach_git_through_their_role(factory):
    from loompa.agents import (
        DeployerAgent,
        InspectorAgent,
        KaizenAgent,
        MasterAgent,
        ProductOwnerAgent,
        WorkerAgent,
    )
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    wt = ctx.worktrees.create("S-009", title="Por papel")
    (wt.path / "a.txt").write_text("a\n")
    for cls in (WorkerAgent, InspectorAgent, ProductOwnerAgent, MasterAgent, KaizenAgent):
        agent = cls(ctx)
        assert agent.git.actor == agent.role != "deployer"
        with pytest.raises(GitAuthorityError):
            agent.git.merge_into_base(wt)
    with pytest.raises(GitAuthorityError):
        ctx.worktrees.merge_into_base(wt)  # nor is the bare engine handle allowed to
    deployer = DeployerAgent(ctx)
    assert deployer.git.actor == "deployer"
    assert deployer.git.commit_all(wt, "feat: a") is not None
    assert deployer.git.merge_into_base(wt)
    ctx.close()


def test_initial_commit_is_the_deployers_and_leaves_secrets_out(tmp_path: Path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    wm = WorktreeManager(repo)
    wm.git("init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(".loompa/*.db\n")
    (repo / "app.py").write_text("print('oi')\n")
    (repo / ".env").write_text("OPENROUTER_API_KEY=whatever\n")
    (repo / "notes.txt").write_text("minha chave: sk-or-v1-" + "a" * 40 + "\n")
    (repo / ".loompa").mkdir()
    (repo / ".loompa" / "state.db").write_text("x")
    (repo / ".loompa" / "config.yaml").write_text("api_key_env: OPENROUTER_API_KEY\n")
    (repo / ".loompa" / "specs" / "S-1").mkdir(parents=True)
    (repo / ".loompa" / "specs" / "S-1" / "spec.md").write_text("# spec\n")
    (repo / ".loompa" / "learnings.md").write_text("# learnings\n")
    with pytest.raises(GitAuthorityError):
        wm.as_role("worker").initial_commit()
    res = wm.as_role("deployer").initial_commit()
    assert res is not None and wm.head_is_valid()
    tracked = set(wm.git("ls-files").splitlines())
    assert tracked == {".gitignore", "app.py", ".loompa/config.yaml"}
    assert res.files == 3
    assert wm.as_role("deployer").initial_commit() is None  # only ever the first
    assert wm.create("S-1").branch.startswith("loompa/s-1")


def test_initial_commit_of_an_empty_repo_still_gives_a_base(tmp_path: Path):
    repo = tmp_path / "vazio"
    repo.mkdir()
    wm = WorktreeManager(repo)
    wm.git("init", "-q", "-b", "main")
    assert wm.as_role("deployer").initial_commit().files == 0
    assert wm.create("S-1").path.is_dir()


def test_a_story_runs_its_own_tests_not_the_main_projects(git_repo: Path):
    """`contas` S-003: the story's worktree had no pytest config; a fix merged on main then gave
    the root `pyproject.toml` one. With the worktree nested in the repo, pytest walked up, took
    the root as rootdir and its `pythonpath = ["src"]`, and imported the main checkout's package
    instead of the story's code."""
    import subprocess
    import sys

    wm = WorktreeManager(git_repo)
    wt = wm.create("S-003")
    (git_repo / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n\n[tool.pytest.ini_options]\npythonpath = ["src"]\n'
    )
    wm.git("add", "-A")
    wm.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fix merged on main")
    (wt.path / "tests").mkdir()
    (wt.path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"],
        cwd=wt.path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert f"rootdir: {wt.path}" in res.stdout, res.stdout[:600]


def test_a_worktree_left_inside_the_repo_moves_out_with_its_work(git_repo: Path):
    legacy = git_repo / ".loompa" / "worktrees"
    old = WorktreeManager(git_repo, legacy)
    wt = old.create("S-001", title="velha")
    (wt.path / "wip.py").write_text("x = 1\n")  # uncommitted work travels with it
    wm = WorktreeManager(git_repo)
    moved = wm.get("S-001")
    assert moved is not None and moved.path == wm.path_for("S-001") and moved.branch == wt.branch
    assert (moved.path / "wip.py").read_text() == "x = 1\n" and not wt.path.exists()
    assert [w.story_id for w in wm.list()] == ["S-001"]


def test_an_unresolved_merge_of_the_base_is_aborted_cleanly(git_repo: Path):
    wm = WorktreeManager(git_repo)
    wt = wm.create("S-002")
    (wt.path / "README.md").write_text("# história\n")
    (wt.path / "uv.lock").write_text("story\n")
    wm.commit_all(wt, "docs: story")
    (git_repo / "README.md").write_text("# main\n")
    (git_repo / "uv.lock").write_text("main\n")
    wm.git("add", "-A")
    wm.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "docs: main")
    deployer = wm.as_role("deployer")
    with pytest.raises(GitAuthorityError):
        wm.as_role("worker").merge_base_into(wt)
    assert wm.behind_base(wt)
    conflicts = deployer.merge_base_into(wt)
    assert conflicts == ["README.md"]  # the lockfile already took the base's copy
    assert (wt.path / "uv.lock").read_text() == "main\n"
    assert wm.has_conflict_markers(wt, conflicts) == ["README.md"]
    deployer.abort_merge(wt)
    assert wm.status(wt) == [] and (wt.path / "README.md").read_text() == "# história\n"
    assert wm.behind_base(wt)  # still on the old base: the delivery will report the conflict


async def test_uncommitted_work_is_kept_as_a_commit_before_the_base_is_merged(factory):
    """An interrupted run leaves a task's work uncommitted; the sync used to skip such a
    worktree, leaving the story testing on the old base."""
    from conftest import git
    from loompa.agents import DeployerAgent
    from loompa.engine import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    wt = ctx.worktrees.create("S-009")
    (wt.path / "wip.py").write_text("x = 1\n")
    (factory.root / "novo.py").write_text("y = 2\n")
    git("add", ".", cwd=factory.root)
    git("commit", "-qm", "main anda", cwd=factory.root)
    state = StoryState(story_id="S-009", title="wip")
    assert DeployerAgent(ctx).sync_with_base(state, wt) == []
    log = git("log", "--oneline", "-3", cwd=wt.path)
    assert "trabalho em andamento" in log and (wt.path / "novo.py").exists()
    assert (wt.path / "wip.py").read_text() == "x = 1\n" and not ctx.worktrees.behind_base(wt)
    await ctx.aclose()


async def test_an_interrupted_merge_is_started_over_not_committed(factory):
    from conftest import git
    from loompa.agents import DeployerAgent
    from loompa.engine import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    wt = ctx.worktrees.create("S-010")
    (wt.path / "README.md").write_text("# história\n")
    ctx.worktrees.commit_all(wt, "docs: story")
    (factory.root / "README.md").write_text("# main\n")
    git("add", ".", cwd=factory.root)
    git("commit", "-qm", "main", cwd=factory.root)
    deployer = DeployerAgent(ctx)
    state = StoryState(story_id="S-010", title="x")
    assert deployer.sync_with_base(state, wt) == ["README.md"]  # stopped here, mid-merge
    assert ctx.worktrees.merge_in_progress(wt)
    again = deployer.sync_with_base(state, wt)  # the run restarts
    assert again == ["README.md"] and "wip" not in git("log", "--oneline", "-3", cwd=wt.path)
    await ctx.aclose()


def test_merged_story_branches_without_a_worktree_are_pruned_by_the_deployer(git_repo: Path):
    wm = WorktreeManager(git_repo)
    deployer = wm.as_role("deployer")
    old = wm.create("S-001", title="Velha")
    (old.path / "a.py").write_text("a = 1\n")
    wm.commit_all(old, "feat: a")
    deployer.merge_into_base(old)
    wm.remove("S-001")  # the old way: worktree gone, branch left behind
    busy = wm.create("S-002", title="Em andamento")  # merged (no commit yet) but in use
    unmerged = wm.create("S-003", title="Aberta")
    (unmerged.path / "b.py").write_text("b = 1\n")
    wm.commit_all(unmerged, "feat: b")
    wm.remove("S-003")  # no worktree, but its work is not in the base: never deleted
    with pytest.raises(GitAuthorityError):
        wm.prune_merged_branches()
    assert deployer.prune_merged_branches() == [old.branch]
    left = wm.git("branch", "--list", "loompa/*", "--format=%(refname:short)").split()
    assert sorted(left) == sorted([busy.branch, unmerged.branch])


def test_a_story_may_keep_editing_what_its_branch_already_changed(git_repo: Path):
    """tamagotchi-retro S-006: after a re-plan, package.json (broken by the story's earlier plan)
    was outside the fence and the Worker asked the founder who may fix it."""
    from types import SimpleNamespace

    from loompa.agents.worker import WorkerAgent
    from loompa.engine.state import StoryState

    wm = WorktreeManager(git_repo)
    wt = wm.create("S-006")
    (wt.path / "package.json").write_text('{"a": 1}{"b": 2}\n')
    wm.commit_all(wt, "wip: earlier plan")
    (wt.path / "src_extra.js").write_text("x\n")  # not committed yet
    assert {"package.json", "src_extra.js"} <= set(wm.changed_files(wt))
    worker = WorkerAgent.__new__(WorkerAgent)
    worker.ctx = SimpleNamespace(worktrees=wm)
    state = StoryState(story_id="S-006", title="t", allowed_paths=["src/persistence.py"])
    fence = worker._fence(state, wt)
    assert fence[0] == "src/persistence.py" and "package.json" in fence
    assert worker._fence(StoryState(story_id="S-006", title="t"), wt) is None  # no plan, no fence


def _diverged(git_repo: Path) -> tuple[WorktreeManager, object]:
    """A story and the base that both changed the same line of README.md since they parted."""
    from conftest import git

    wm = WorktreeManager(git_repo)
    wt = wm.create("S-010")
    (wt.path / "README.md").write_text("# story version\n")
    wm.commit_all(wt, "feat: story")
    (git_repo / "README.md").write_text("# main version\n")
    git("commit", "-qam", "feat: another delivery", cwd=git_repo)
    return wm.as_role("deployer"), wt


def _main_is_clean(git_repo: Path) -> bool:
    from conftest import git

    return (
        not git("status", "--porcelain", "--untracked-files=no", cwd=git_repo)
        and not (git_repo / ".git" / "MERGE_HEAD").exists()
    )


def test_a_merge_into_the_base_that_conflicts_never_touches_the_main_checkout(git_repo: Path):
    """Tamagotchi SP-008: the failed merge stayed half-done in the main checkout, conflict
    markers in the product's index.html, and the next approval's merge tripped over it."""
    from loompa.worktrees import MergeConflict

    deployer, wt = _diverged(git_repo)
    head = deployer.git("rev-parse", "HEAD")
    assert deployer.conflicts_with_base(wt.branch, "main") == ["README.md"]
    with pytest.raises(MergeConflict) as exc:
        deployer.merge_into_base(wt)
    assert exc.value.files == ["README.md"]
    assert _main_is_clean(git_repo) and deployer.git("rev-parse", "HEAD") == head
    assert (git_repo / "README.md").read_text() == "# main version\n"


def test_a_merge_that_fails_without_the_precheck_is_aborted(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    """A git older than 2.38 cannot answer `merge-tree --write-tree`: the merge itself finds
    the conflict, and it is aborted before the error goes up."""
    from loompa.worktrees import MergeConflict

    deployer, wt = _diverged(git_repo)
    monkeypatch.setattr(WorktreeManager, "conflicts_with_base", lambda self, b, base: None)
    with pytest.raises(MergeConflict) as exc:
        deployer.merge_into_base(wt)
    assert exc.value.files == ["README.md"] and _main_is_clean(git_repo)


def test_a_merge_left_half_done_in_main_is_refused_not_stacked(git_repo: Path):
    """Someone else's merge in progress there is not the Deployer's to finish or discard: it
    says so, and the diagnosis decides (`clean_main_merge`)."""
    deployer, wt = _diverged(git_repo)
    deployer.git("merge", wt.branch, check=False)  # conflicts, and stays half-done
    assert deployer.base_merge_in_progress()
    with pytest.raises(GitError, match="already in progress"):
        deployer.merge_into_base(wt)
    deployer.abort_base_merge()
    assert _main_is_clean(git_repo)


def test_the_diagnosis_does_not_see_the_factory_files_as_founder_work(git_repo: Path):
    (git_repo / ".loompa").mkdir()
    (git_repo / ".loompa" / "learnings.md").write_text("x\n")
    (git_repo / "notes.txt").write_text("mine\n")
    status = WorktreeManager(git_repo).main_status()
    assert "notes.txt" in status and ".loompa" not in status


def test_a_story_branch_never_carries_the_factory_records(git_repo):
    """12.1, tamagotchi S-060: the branch committed `.loompa/specs/S-060/tasks.md` and the
    merge stopped on "untracked working tree files would be overwritten by merge"."""
    from loompa.worktrees import WorktreeManager

    wm = WorktreeManager(git_repo)
    wt = wm.create("S-001", title="registros")
    (wt.path / ".loompa" / "specs" / "S-001").mkdir(parents=True)
    (wt.path / ".loompa" / "specs" / "S-001" / "tasks.md").write_text("- [x] T1\n")
    (wt.path / "app.py").write_text("x = 1\n")
    wm.commit_all(wt, "feat: x")
    tracked = wm.git("ls-files", cwd=wt.path).split()
    assert "app.py" in tracked and not any(p.startswith(".loompa/") for p in tracked)
    # an older branch that did carry them gets them back out before the merge
    wm.git("add", "-f", ".loompa/specs/S-001/tasks.md", cwd=wt.path)
    wm.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "old", cwd=wt.path)
    assert wm.drop_factory_records(wt) == [".loompa/specs/S-001/tasks.md"]
    assert ".loompa/specs/S-001/tasks.md" not in wm.git("ls-files", cwd=wt.path).split()
    (git_repo / ".loompa" / "specs" / "S-001").mkdir(parents=True, exist_ok=True)
    (git_repo / ".loompa" / "specs" / "S-001" / "tasks.md").write_text("- [ ] T1\n")  # main's copy
    wm.as_role("deployer").merge_into_base(wt)
    assert (git_repo / "app.py").read_text() == "x = 1\n"


def test_a_replan_starts_from_a_clean_branch_and_keeps_the_attempt(git_repo):
    """12.1, S-061: the second plan was built on the first plan's commits and leftover tests."""
    from loompa.worktrees import WorktreeManager

    wm = WorktreeManager(git_repo)
    wt = wm.create("S-001", title="tentativa")
    (wt.path / "velho.py").write_text("x = 1\n")
    wm.commit_all(wt, "feat: primeira tentativa")
    attempt = wm.git("rev-parse", "HEAD", cwd=wt.path)
    ref = wm.as_role("deployer").keep_attempt_and_reset(wt, "S-001-2")
    assert ref == "refs/loompa/attempts/S-001-2"
    assert wm.git("rev-parse", ref, cwd=wt.path) == attempt  # kept for analysis
    assert not (wt.path / "velho.py").exists()
    assert wm.as_role("deployer").keep_attempt_and_reset(wt, "S-001-3") == ""  # nothing new


def test_a_task_commit_never_takes_root_node_modules_and_drops_tracked_junk(git_repo: Path):
    """app-batucada SF-004 (20/11): `:!**/node_modules/**` missed the folder at the root and the
    first task committed 2451 files of node_modules."""
    wm = WorktreeManager(git_repo)
    wt = wm.create("S-900", title="junk")
    (wt.path / "node_modules" / "a").mkdir(parents=True)
    (wt.path / "node_modules" / "a" / "x.js").write_text("x")
    (wt.path / "app.ts").write_text("export {}")
    wm.commit_all(wt, "feat: app")
    tracked = git("ls-files", cwd=wt.path)
    assert "app.ts" in tracked and "node_modules" not in tracked
    # a branch that already carries it (committed before the fix) lets it go on the next commit
    git("add", "-f", "node_modules/a/x.js", cwd=wt.path)
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "old", cwd=wt.path)
    (wt.path / "app.ts").write_text("export const a = 1")
    wm.commit_all(wt, "feat: more")
    assert "node_modules" not in git("ls-files", cwd=wt.path)
    assert (wt.path / "node_modules" / "a" / "x.js").is_file()  # the install's files stay on disk


def test_a_story_never_commits_build_output_the_base_does_not_track(git_repo: Path):
    """app-batucada SF-004 (21/11): `dist/` from the smoke check's build went into a commit, and
    the Worker had no git to take it out again. A build the base versions stays versioned."""
    wm = WorktreeManager(git_repo)
    wt = wm.create("S-901", title="build")
    (wt.path / "dist" / "assets").mkdir(parents=True)
    (wt.path / "dist" / "assets" / "i.css").write_text("a{}")
    (wt.path / "src").mkdir()
    (wt.path / "src" / "dist.ts").write_text("export {}")  # a name, not the folder
    wm.commit_all(wt, "feat: app")
    tracked = git("ls-files", cwd=wt.path)
    assert "src/dist.ts" in tracked and "dist/assets" not in tracked
    git("add", "-f", "dist/assets/i.css", cwd=wt.path)  # committed before the fix
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "old", cwd=wt.path)
    (wt.path / "src" / "dist.ts").write_text("export const a = 1")
    wm.commit_all(wt, "feat: more")
    assert "dist/" not in git("ls-files", cwd=wt.path)
    assert (wt.path / "dist" / "assets" / "i.css").is_file()
    (wt.path / "dist" / "assets" / "i.css").write_text("b{}")  # the next build writes it again
    assert "dist" not in wm.diff_working(wt) and not any("dist" in x for x in wm.status(wt))
    # a product that versions its build on the base keeps it
    (git_repo / "coverage").mkdir()
    (git_repo / "coverage" / "r.txt").write_text("1")
    git("add", "coverage/r.txt", cwd=git_repo)
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base", cwd=git_repo)
    wt2 = wm.create("S-902", title="versioned")
    (wt2.path / "coverage" / "r.txt").write_text("2")
    wm.commit_all(wt2, "feat: report")
    assert "coverage/r.txt" in git("ls-files", cwd=wt2.path)
    assert git("show", "HEAD:coverage/r.txt", cwd=wt2.path).strip() == "2"



def test_build_output_the_gitignore_already_ignores_still_commits(git_repo: Path):
    """SF-004 (21/11): with `dist/` in .gitignore, the exclusion made `git add` fail ("The
    following paths are ignored") and the fix pass's commit with it."""
    wm = WorktreeManager(git_repo)
    wt = wm.create("S-903", title="ignored")
    (wt.path / ".gitignore").write_text("dist/\n")
    (wt.path / "dist").mkdir()
    (wt.path / "dist" / "a.js").write_text("x")
    git("add", "-f", "dist/a.js", cwd=wt.path)  # tracked before it was ignored, as on SF-004
    (wt.path / "app.ts").write_text("export {}")
    assert wm.commit_all(wt, "feat: app") is not None
    tracked = git("ls-files", cwd=wt.path)
    assert "app.ts" in tracked and "dist/a.js" not in tracked
    assert "dist" not in wm.diff_working(wt)
