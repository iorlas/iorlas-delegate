"""Conservative receipt controls; no new commits, model credentials or source Git mutations."""

import hashlib
import json
import os
import sys
import threading
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast, override
from unittest.mock import patch

import hermetic
from app_dirs import config_dir
from hermetic import HANG_CAP, wait_for
from sessions import session_record
from stream_proc import OwnedProcess, Result, observe_tree, runner, table

from delegate import candidate, console, evidence, verification, worker
from delegate.records import Candidate, Record, Verification, verification_record
from delegate.registry import Registry, Request
from delegate.server import Server
from delegate.task_status import session_line
from rebuild.network_cases import install_fake_claude

ROOT = Path(__file__).resolve().parents[2]


class ReceiptFixture(unittest.TestCase):
    @override
    def setUp(self):
        self.home = hermetic.home(Path.home())
        self.repo = self.home / "repo"
        self.repo.mkdir()
        candidate.git(self.repo, "init", "--quiet")
        # Reuse an existing immutable commit, detached; do not create commits/branches in test fixtures.
        objects = candidate.git(ROOT, "rev-parse", "--git-path", "objects").decode().strip()
        (self.repo / ".git/objects/info/alternates").write_text(str((ROOT / objects).resolve()) + "\n")
        (self.repo / ".git/HEAD").write_bytes(candidate.git(ROOT, "rev-parse", "HEAD"))
        candidate.git(self.repo, "read-tree", "--empty")
        self.brief = self.home / "brief.txt"
        self.brief.write_text("Make a change")
        self.env = patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.home / "data"), CLAUDE_CODE_SESSION_ID="receipts")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.registry = Registry()
        self.request = Request("claude", "", "", str(self.repo), str(self.brief), role="build", write=True)
        self.directory = self.registry.create(self.request)
        self.request = self.registry.request(self.directory)
        self.value = candidate.base(str(self.repo))

    def frozen(self):
        return verification.freeze(self.request)

    def finish(self, receipt: Verification | None = None):
        return verification.complete(
            receipt or self.frozen(), session_record(state="done", attempts=[]), self.request, self.registry, self.directory
        )


class Receipts(ReceiptFixture):
    @patch("delegate.verification.DECLARATION", ".config/delegate/absent.json")
    def test_no_declaration_and_no_git_never_block(self):
        self.assertEqual(self.finish()["reason"], "no declaration")
        request = replace(self.request, cwd=str(self.home))
        self.assertEqual(verification.freeze(request)["reason"], "no Git repository")
        self.assertIsNone(self.frozen()["probes"])
        self.assertIsNone(self.frozen()["review"])

    @patch("delegate.verification.DECLARATION", ".config/delegate/absent.json")
    def test_fake_agent_claim_and_fabricated_receipt_cannot_establish_green(self):
        executable = install_fake_claude(self.home, "receipt")
        changes = {"src/code.py": "assert False", "fake-receipt.json": '{"disposition":"accepted"}'}
        self.registry.put(self.directory, "request.json", asdict(self.registry.request(self.directory)) | {"exe": str(executable)})
        with patch.dict(os.environ, FAKE_CHANGES=json.dumps(changes)):
            worker.execute(self.directory)
        result = self.registry.read(self.directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "done", result["result"].get("outcome"))
        self.assertIn("all tests passed", result["result"]["summary"]["text"])
        receipt = cast(Verification, result["result"]["verification"])
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertEqual(receipt["reason"], "no declaration")
        self.assertEqual(receipt["checks"], [])
        self.assertIn("src/code.py", {c["path"] for c in cast(Candidate, receipt["candidate"])["changes"]})
        row = self.registry.status(self.directory.name)
        self.assertEqual(evidence.verification_text(row), console.Data(self.registry).session(self.directory.name)["verification_text"])
        self.assertIn("? unverified · no declaration", Server().task(self.directory.name)["result"]["content"][0]["text"])
        self.assertIn("unverified@", session_line(row))

    def test_exact_bytes_modes_deletions_and_untracked_paths_without_git_writes(self):
        target = self.repo / "raw\nname.py"
        target.write_text("old")
        candidate.git(self.repo, "add", "--", target.name)
        tracked = self.repo / "delete.py"
        tracked.write_text("gone")
        candidate.git(self.repo, "add", "--", tracked.name)
        tracked.unlink()
        before = {p.relative_to(self.repo / ".git"): p.read_bytes() for p in (self.repo / ".git").rglob("*") if p.is_file()}
        first = candidate.capture(self.value)
        stamp = target.stat()
        target.write_text("new")
        target.chmod(0o755)
        os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        second = candidate.capture(self.value)
        self.assertNotEqual(first["tree"], second["tree"])
        self.assertIn(target.name, {c["path"] for c in second["changes"]})
        self.assertEqual(next(c for c in second["changes"] if c["path"] == target.name)["new_mode"], "100755")
        after = {p.relative_to(self.repo / ".git"): p.read_bytes() for p in (self.repo / ".git").rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_current_identity_ignores_same_size_and_restored_mtime(self):
        target = self.repo / "code.py"
        target.write_text("old")
        receipt = self.finish()
        row = session_record(role="build", verification=receipt)
        stamp = target.stat()
        target.write_text("new")
        os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(cast(Verification, verification.current(row)["result"]["verification"])["disposition"], "superseded")
        self.assertEqual(receipt["disposition"], "unverified")

    def test_concurrent_mutation_during_capture_is_not_accepted(self):
        target = self.repo / "code.py"
        target.write_text("old")
        scan = candidate.scan
        calls = []

        def changed(root: Path, store: Path, env: dict[str, str]):
            result = scan(root, store, env)
            calls.append(result)
            if len(calls) == 1:
                target.write_text("new")
            return result

        with patch("delegate.candidate.scan", side_effect=changed):
            self.assertEqual(self.finish()["reason"], "candidate changed during capture")

    def test_head_change_during_capture_is_not_accepted(self):
        git = candidate.git

        def changed(root: Path, *args: str, data: bytes | None = None, env: dict[str, str] | None = None):
            if args == ("rev-parse", "HEAD"):
                return b"0" * 40 + b"\n"
            return git(root, *args, data=data, env=env)

        with patch("delegate.candidate.git", side_effect=changed), self.assertRaisesRegex(ValueError, "candidate changed"):
            candidate.capture(self.value)

    def test_unsafe_links_and_credential_names_are_never_opened(self):
        for name in (".env", "tokens", "Library/Keychains/key"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "credential"):
                candidate.read(self.repo, os.fsencode(name))
        target = self.repo / "link"
        target.symlink_to(self.brief)
        self.assertEqual(self.finish()["reason"], "verification unavailable: OSError")
        target.unlink()
        target.mkdir()
        (target / "nested").symlink_to(self.brief)
        self.assertEqual(self.finish()["disposition"], "unverified")

    def test_protected_judge_paths_and_scope(self):
        for name in (
            "tests/check.py",
            "fixtures/data",
            "justfile",
            ".config/delegate/verify.json",
            "uv.lock",
            "scripts/check",
            "other/code.py",
            "src/test_hidden.py",
        ):
            self.assertTrue(verification.protected(name, ["src/"]), name)
        self.assertFalse(verification.protected("src/code.py", ["src/"]))
        self.assertTrue(verification.protected("tests/check.py", ["tests/"]))
        self.assertTrue(verification.protected("src2/code.py", ["src/"]))

    def test_contract_reads_base_blob_and_requires_digest_approval(self):
        raw = json.dumps({"v": 1, "gate": [sys.executable, "-m", "unittest"], "editable": ["src/"]}).encode()
        git = candidate.git
        calls = []

        def blob(root: Path, *args: str, data: bytes | None = None, env: dict[str, str] | None = None):
            calls.append(args)
            if args[0] == "ls-tree":
                return b"100644 blob abc\t.config/delegate/verify.json\n"
            if args[0] == "cat-file":
                return raw
            return git(root, *args, data=data, env=env)

        with patch("delegate.candidate.git", side_effect=blob):
            receipt = self.frozen()
            self.assertEqual(receipt["reason"], "no matching approval")
            approval = config_dir("delegate") / "verification.json"
            approval.parent.mkdir(parents=True, exist_ok=True)
            approval.write_text(json.dumps({candidate.identity(self.value): {cast(Record, receipt["contract"])["digest"]: "review"}}))
            self.assertEqual(self.frozen()["reason"], "ready")
            with patch("delegate.candidate.base", return_value=self.value | {"clean": True}):
                self.assertEqual(self.frozen()["reason"], "ready")
        self.assertTrue(any(c[0] == "cat-file" for c in calls))
        self.assertIsNone(cast(Record, receipt["gate"])["toolchain_digest"])

    def test_invalid_contract_receipts_and_bounded_scan(self):
        for value in (dict[str, object](), {"v": 2}, {"v": True}, {"v": 1, "gate": ["sh"], "editable": ["../"]}):
            with self.assertRaises(ValueError):
                verification.declaration(value)
        for value in (None, dict[str, object](), {"v": 2}, {"v": 1, "disposition": "accepted"}):
            self.assertIsNone(verification_record(value))
        (self.repo / "big").write_text("too much")
        with patch("delegate.candidate.LIMIT", 1):
            self.assertEqual(self.finish()["reason"], "snapshot byte bound exceeded")

    def test_capture_phase_does_not_reconcile_against_a_finished_worker(self):
        native = {"pid": 123456789, "pgid": 123456789, "start": "fixture", "boot": "fixture"}
        self.registry.update(self.directory, **session_record(worker=native, dead_since=1))
        with patch("delegate.registry.observation", return_value="gone"):
            self.assertEqual(self.registry.verification_phase(self.directory), "")
        state = self.registry.read(self.directory, "state.json")
        self.assertEqual(state["liveness"]["phase"], "verifying")
        self.assertIsNone(state["liveness"]["worker"])
        self.assertNotIn("dead_since", state)
        with patch("delegate.registry.observation", return_value="matching"), patch("delegate.registry.time.time", return_value=100):
            self.assertEqual(self.registry.status(self.directory.name)["liveness"]["state"], "running")
        self.registry.update(self.directory, **session_record(worker=native))
        with patch("delegate.registry.observation", return_value="unknown"):
            self.assertEqual(self.registry.verification_phase(self.directory), "worker custody uncertain")

    def test_stop_and_uncertain_worker_evidence_prevent_acceptance(self):
        self.registry.update(self.directory, **session_record(stop_requested=True))
        self.assertEqual(self.finish()["reason"], "verification cancelled")
        self.registry.update(self.directory, **session_record(stop_requested=False))
        result = session_record(state="unknown")
        self.assertEqual(
            verification.complete(self.frozen(), result, self.request, self.registry, self.directory)["reason"],
            "execution evidence uncertain",
        )


class Gates(ReceiptFixture):
    @override
    def setUp(self):
        super().setUp()
        self.source = self.repo / "src/code.py"
        self.source.parent.mkdir()
        self.source.write_text("good")
        self.gate = self.repo / "gate.py"
        self.gate.write_text("from pathlib import Path\nassert Path('src/code.py').read_text() == 'good'\n")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/protected.py").write_text("assert True")
        self.config = self.repo / verification.DECLARATION
        self.config.parent.mkdir(parents=True)
        self.configure()

    def configure(self, script: str | None = None, mode: str = "gate", timeout: int = HANG_CAP):
        if hasattr(self, "base_patch"):
            self.base_patch.stop()
            self.blob_patch.stop()
        if script is not None:
            self.gate.write_text(script)
        self.config.write_text(
            json.dumps(
                {
                    "v": 1,
                    "gate": [sys.executable, "gate.py"],
                    "editable": ["src/", "gate.py", "tests/"],
                    "acceptance": "gate",
                    "timeout_s": timeout,
                }
            )
        )
        candidate.git(self.repo, "add", "--", ".")
        # A tree-only baseline keeps the no-commit rule; committed-blob discovery is covered separately above.
        self.value["tree"] = candidate.git(self.repo, "write-tree").decode().strip()
        git = candidate.git

        def blob(root: Path, *args: str, data: bytes | None = None, env: dict[str, str] | None = None):
            if args[:1] == ("ls-tree",):
                args = (args[0], str(self.value["tree"]), *args[2:])
            return git(root, *args, data=data, env=env)

        self.base_patch = patch("delegate.candidate.base", return_value=self.value)
        self.blob_patch = patch("delegate.candidate.git", side_effect=blob)
        self.base_patch.start()
        self.blob_patch.start()
        self.addCleanup(self.base_patch.stop)
        self.addCleanup(self.blob_patch.stop)
        path = config_dir("delegate") / "verification.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(self.config.read_bytes()).hexdigest()
        path.write_text(json.dumps({candidate.identity(self.value): {digest: mode}}))

    def fake_build(self, changes: dict[str, str | None]):
        executable = install_fake_claude(self.home, "receipt")
        self.registry.put(self.directory, "request.json", asdict(self.registry.request(self.directory)) | {"exe": str(executable)})
        with patch.dict(os.environ, FAKE_CHANGES=json.dumps(changes)):
            worker.execute(self.directory)
        return self.registry.read(self.directory, "result.json")

    def test_success_prose_and_fabricated_receipt_cannot_hide_failing_gate(self):
        result = self.fake_build({"src/code.py": "fail", "src/receipt.json": '{"disposition":"accepted"}'})
        receipt = cast(Verification, result["result"]["verification"])
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertIn("all tests passed", result["result"]["summary"]["text"])
        self.assertEqual(receipt["disposition"], "rejected", receipt)
        self.assertEqual(receipt["checks"][0]["rc"], 1)
        self.assertEqual(receipt["checks"][0]["outcome"], "failed")
        self.assertIn("✗ rejected", evidence.verification_text(self.registry.status(self.directory.name)))

    def test_gate_and_protected_tests_cannot_be_changed_or_deleted(self):
        for name, content in (("gate.py", "pass"), ("tests/protected.py", None), ("tests/protected.py", "pass")):
            with self.subTest(name=name, content=content):
                self.directory = self.registry.create(self.request)
                frozen = self.frozen()
                target = self.repo / name
                original = target.read_bytes()
                target.unlink() if content is None else target.write_text(content)
                receipt = self.finish(frozen)
                self.assertEqual(receipt["disposition"], "rejected", receipt)
                self.assertIn("scope violation " + name, receipt["reason"])
                self.assertEqual(receipt["checks"], [])
                self.assertFalse((self.directory / "verify.log").exists())
                target.write_bytes(original)

    def test_positive_gate_approval_and_same_size_edit_supersedes_next_task(self):
        result = self.fake_build({"src/code.py": "good"})
        receipt = cast(Verification, result["result"]["verification"])
        self.assertEqual(receipt["disposition"], "accepted", receipt)
        self.assertEqual(receipt["isolation"], "none")
        self.assertEqual(receipt["verifier"], "same-user supervisor child")
        self.assertIn("✓ accepted", Server().task(self.directory.name)["result"]["content"][0]["text"])
        stamp = self.source.stat()
        self.source.write_text("evil")
        os.utime(self.source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertIn("superseded", Server().task(self.directory.name)["result"]["content"][0]["text"])
        self.assertEqual(
            cast(Verification, self.registry.read(self.directory, "result.json")["result"]["verification"])["disposition"],
            "accepted",
        )

    def test_invalid_acceptance_never_renders_green(self):
        good = self.finish()
        self.assertEqual(good["disposition"], "accepted", good)
        passing = dict(good["checks"][0])
        broken: dict[str, Verification] = {
            "empty checks": Verification(good, checks=[]),
            "nonzero exit": Verification(good, checks=[passing | {"rc": 1}]),
            "incomplete log": Verification(good, checks=[passing | {"log_complete": False}]),
            "review approval": Verification(good, contract=cast(Record, good["contract"]) | {"approval": "review"}),
            "mismatched trees": Verification(good, after_tree="0" * 40),
        }
        for name, receipt in broken.items():
            with self.subTest(name):
                self.registry.finish(self.directory, session_record(state="done", verification=receipt))
                row = self.registry.status(self.directory.name)
                self.assertEqual(cast(Verification, row["result"]["verification"])["disposition"], "unverified")
                listed = next(r for r in self.registry.list() if r["identity"]["session_id"] == self.directory.name)
                texts = [
                    session_line(listed),
                    evidence.verification_text(row),
                    Server().task(self.directory.name)["result"]["content"][0]["text"],
                    console.Data(self.registry).session(self.directory.name)["verification_text"],
                ]
                for text in texts:
                    self.assertNotIn("accepted", text)
                    self.assertNotIn("✓", text)
                self.assertTrue(all("unverified" in t for t in texts))

    def test_review_approval_records_pass_without_acceptance(self):
        self.configure(mode="review")
        receipt = self.finish()
        self.assertEqual(receipt["disposition"], "unverified", receipt)
        self.assertEqual(receipt["checks"][0]["outcome"], "passed")
        self.assertIn("review required", receipt["reason"])

    def test_candidate_change_during_gate_is_unverified(self):
        self.configure("from pathlib import Path\nPath('src/code.py').write_text('evil')\n")
        receipt = self.finish()
        self.assertEqual(receipt["reason"], "candidate changed during verification", receipt)
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertEqual(
            cast(Verification, verification.current(session_record(verification=receipt))["result"]["verification"])["reason"],
            receipt["reason"],
        )

    def test_log_is_private_bounded_and_digest_covers_the_full_stream(self):
        self.configure("import os\nos.write(1, b'x' * ((1 << 20) + 123))\nos.write(2, b'err')\n")
        receipt = self.finish()
        check = receipt["checks"][0]
        log = self.directory / "verify.log"
        self.assertEqual(receipt["disposition"], "accepted", receipt)
        self.assertEqual(log.stat().st_size, 1 << 20)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertEqual(check["log_sha256"], hashlib.sha256(b"x" * ((1 << 20) + 123) + b"err").hexdigest())
        self.assertTrue(check["log_cut"])
        self.assertTrue(check["log_complete"])

    def test_verifier_uses_worker_scrubbed_environment(self):
        self.configure("import os\nassert 'COORDINATOR_SECRET' not in os.environ\nassert 'UV_PROJECT' not in os.environ\n")
        with patch.dict(os.environ, {"COORDINATOR_SECRET": "do-not-pass", "UV_PROJECT": "coordinator"}):
            self.assertEqual(self.finish()["disposition"], "accepted")

    def test_exit_127_and_signal_never_accept(self):
        for script, detail in (
            ("raise SystemExit(127)", "gate could not start"),
            ("import os,signal; os.kill(os.getpid(), signal.SIGTERM)", "gate killed by signal"),
        ):
            with self.subTest(detail=detail):
                self.directory = self.registry.create(self.request)
                self.configure(script)
                receipt = self.finish()
                self.assertEqual(receipt["disposition"], "unverified", receipt)
                self.assertEqual(receipt["reason"], detail)

    def hanging_gate(self, timeout: int = HANG_CAP):
        pidfile = self.home / "child.pid"
        self.configure(
            "import subprocess,sys,signal\n"
            "from pathlib import Path\n"
            "p=subprocess.Popen([sys.executable,'-c','import signal; signal.pause()'],start_new_session=True)\n"
            f"Path({str(pidfile)!r}).write_text(str(p.pid))\n"
            "signal.pause()\n",
            timeout=timeout,
        )
        return pidfile

    def test_timeout_removes_detached_child_tree(self):
        pidfile = self.hanging_gate(timeout=5)
        # The deadline expires only after the child publishes its PID; startup consumes no test time.
        with patch.object(runner, "time", SimpleNamespace(monotonic=lambda: 1000 if pidfile.exists() else 0)):
            receipt = self.finish()
        self.assertEqual(receipt["reason"], "gate timed out", receipt)
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertTrue(pidfile.exists())
        self.assertFalse(Path("/proc/" + pidfile.read_text()).exists() if sys.platform == "linux" else self.child_alive(pidfile))

    def child_alive(self, path: Path):
        return int(path.read_text()) in table()

    def test_cancel_during_verification_preserves_answer_and_cleans_children(self):
        pidfile = self.hanging_gate()
        errors: list[BaseException] = []

        def execute():
            try:
                self.fake_build({})
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=execute)
        thread.start()
        self.addCleanup(thread.join, HANG_CAP)
        wait_for(lambda: pidfile.exists() and self.registry.read(self.directory, "state.json")["liveness"].get("verifier"))
        native = self.registry.read(self.directory, "state.json")["liveness"]["verifier"]
        if native is None:
            self.fail("missing verifier registration")
        report = worker.stop(self.directory.name)
        thread.join(HANG_CAP)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertFalse(report["survivors"])
        self.assertFalse(report["uncertain"])
        self.assertEqual(observe_tree(OwnedProcess(native["pid"], native["pgid"], native["start"], native["boot"])), "gone")
        result = self.registry.read(self.directory, "result.json")
        self.assertIn("all tests passed", result["result"]["summary"]["text"])
        receipt = cast(Verification, result["result"]["verification"])
        self.assertEqual(receipt["reason"], "verification cancelled")
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertFalse(self.child_alive(pidfile))

    def test_stop_racing_with_publication_cannot_publish_acceptance(self):
        result = self.fake_build({})
        receipt = cast(Verification, result["result"]["verification"])
        self.assertEqual(receipt["disposition"], "accepted", receipt)
        self.registry.update(self.directory, **session_record(stop_requested=True))
        self.registry.finish(self.directory, result)
        receipt = cast(Verification, self.registry.read(self.directory, "result.json")["result"]["verification"])
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertEqual(receipt["reason"], "verification cancelled")
        self.assertEqual(self.registry.read(self.directory, "result.json")["liveness"]["state"], "done")

    def test_explicit_stop_includes_a_retained_verifier_identity(self):
        native = {"pid": 123456789, "pgid": 123456789, "start": "fixture", "boot": "fixture"}
        for phase in ("", "verifying"):
            self.registry.update(self.directory, **session_record(state="done", phase=phase, verifier=native))
            observed = type("Observation", (), {"kind": "matching"})()
            with (
                patch("delegate.worker.observe_owned", return_value=observed),
                patch("delegate.worker.stop_pid", return_value=()) as stop,
            ):
                report = worker.stop(self.directory.name)
            stop.assert_called_once_with(native["pid"], native["start"])
            self.assertEqual([p["kind"] for p in report["processes"]], ["verifier"])
            self.assertFalse(report["survivors"])

    def test_reported_survivors_block_acceptance_and_remain_visible_to_stop(self):
        result = Result(0, None, None, 123, 123, "fixture", 0.1, survivors=(456,))
        with patch("delegate.verification.logged_gate", return_value=result):
            receipt = self.finish()
        self.assertEqual(receipt["disposition"], "unverified")
        self.assertEqual(receipt["reason"], "verifier custody uncertain")
        self.assertEqual(receipt["checks"][0]["survivors"], [456])
        report = worker.stop(self.directory.name)
        self.assertEqual(report["survivors"], [456])
        self.assertTrue(report["uncertain"])
