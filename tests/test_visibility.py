"""Plan 27.3.9 (B8): who can read the repository is asked at the opening; a public or shared
one keeps the company documents out of git, and they stay on this machine."""

from conftest import git
from loompa import visibility
from loompa.comms import FounderAnswer
from loompa.factory import Factory, bootstrap_factory
from test_engine import make_ctx


def _ctx(git_repo, hub, tmp_path, *, origin: bool = True):
    bootstrap_factory(git_repo, name="Vis", store=hub, force_mode="brownfield", kind="comercial")
    if origin:
        bare = tmp_path / "o.git"
        git("init", "-q", "--bare", str(bare), cwd=tmp_path)
        git("remote", "add", "origin", str(bare), cwd=git_repo)
    return make_ctx(Factory.open(git_repo))


def test_without_origin_nothing_is_asked(git_repo, hub, tmp_path):
    ctx = _ctx(git_repo, hub, tmp_path, origin=False)
    assert not visibility.ask(ctx)
    ctx.close()


def test_a_shared_repository_keeps_the_company_documents_local(git_repo, hub, tmp_path):
    ctx = _ctx(git_repo, hub, tmp_path)
    company = git_repo / ".loompa" / "company"
    assert any(company.iterdir())
    git("add", "-f", ".loompa/company", cwd=git_repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "docs", cwd=git_repo)
    assert git("ls-files", ".loompa/company", cwd=git_repo)

    assert visibility.ask(ctx) and not visibility.ask(ctx)  # once
    note = next(m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == visibility.REF)
    assert not note.executive_audit()
    assert visibility.on_answer(ctx, note, FounderAnswer(option_key="shared"))
    assert ctx.config.git.visibility == "shared"
    assert not git("ls-files", ".loompa/company", cwd=git_repo)  # out of git
    assert any(company.iterdir())  # still on this machine
    assert git("status", "--porcelain", "--", ".loompa/company", cwd=git_repo) == ""  # ignored
    ctx.close()


def test_a_private_repository_changes_nothing(git_repo, hub, tmp_path):
    ctx = _ctx(git_repo, hub, tmp_path)
    head = git("rev-parse", "HEAD", cwd=git_repo)
    assert visibility.set_visibility(ctx, "private") == []
    assert git("rev-parse", "HEAD", cwd=git_repo) == head
    ctx.close()
